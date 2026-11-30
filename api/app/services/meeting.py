"""
Meeting domain service: manages meeting lifecycles, sessions, participants, and event logs.
"""

from datetime import datetime, timezone
import json
import re
import secrets
from typing import Any
import uuid
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.integrations.base import MeetingPlatform, MeetingSessionStatus, ParticipantRole
from app.integrations.mock.provider import MockMeetingProvider
from app.integrations.registry import get_provider_registry
from app.models.meeting import Meeting
from app.models.meeting_participant import MeetingParticipant
from app.models.meeting_session import MeetingSession
from app.models.provider_event import ProviderEvent
from app.schemas.meeting import (
    ConnectMeetingResponse,
    CreateMeetingRequest,
    MeetingDetailResponse,
    MeetingResponse,
    MeetingStatusResponse,
    ParticipantResponse,
    SessionResponse,
    SimulateParticipantRequest,
    SimulateSpeakingRequest,
)
from app.services.integration import IntegrationService

logger = get_logger(__name__)


class MeetingService:
    """Manages meetings, connections, simulated attendees, and event idempotency."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.registry = get_provider_registry()
        self.integration_service = IntegrationService(db)

    async def create_meeting(
        self,
        user_id: uuid.UUID,
        request: CreateMeetingRequest,
    ) -> MeetingResponse:
        """Create a new meeting. Supports Mock preset or real platforms (Zoom, Meet, Teams)."""
        platform_key = request.platform.lower()
        provider = self.registry.get(platform_key)

        external_id = request.external_meeting_id
        meeting_url = request.meeting_url
        title = request.title

        if platform_key == MeetingPlatform.YOUTUBE_LIVE.value:
            video_id = self._youtube_video_id(meeting_url)
            if not video_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="A valid YouTube video or live-stream URL is required.",
                )
            if external_id and external_id != video_id:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The YouTube video ID does not match the provided URL.",
                )
            external_id = video_id

        # If Mock provider and no external_id was supplied, generate simulated metadata
        if isinstance(provider, MockMeetingProvider) and not external_id:
            mock_meta = await provider.create_mock_meeting(title=title)
            external_id = mock_meta.external_meeting_id
            meeting_url = mock_meta.join_url
        elif not external_id:
            external_id = f"ext-{secrets.token_hex(4)}"

        meeting = Meeting(
            user_id=user_id,
            title=title,
            platform=provider.platform.value,
            status="scheduled",
            external_meeting_id=external_id,
            meeting_url=meeting_url,
        )
        self.db.add(meeting)
        await self.db.commit()
        await self.db.refresh(meeting)

        logger.info("Meeting created", meeting_id=str(meeting.id), platform=meeting.platform, user_id=str(user_id))
        return MeetingResponse.model_validate(meeting)

    @staticmethod
    def _youtube_video_id(meeting_url: str | None) -> str | None:
        if not meeting_url:
            return None
        try:
            parsed = urlsplit(meeting_url)
        except ValueError:
            return None
        host = (parsed.hostname or "").lower().removeprefix("www.")
        if parsed.scheme != "https" or host not in {"youtube.com", "m.youtube.com", "youtu.be"}:
            return None
        parts = [part for part in parsed.path.split("/") if part]
        if host == "youtu.be":
            video_id = parts[0] if parts else ""
        else:
            video_id = parse_qs(parsed.query).get("v", [""])[0]
            if not video_id and len(parts) > 1 and parts[0] in {"live", "embed", "shorts"}:
                video_id = parts[1]
        return video_id if re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) else None

    async def list_user_meetings(self, user_id: uuid.UUID) -> list[MeetingResponse]:
        """List all meetings for the authenticated user."""
        stmt = (
            select(Meeting)
            .where(Meeting.user_id == user_id)
            .order_by(Meeting.created_at.desc())
        )
        result = await self.db.execute(stmt)
        meetings = result.scalars().all()

        responses: list[MeetingResponse] = []
        for m in meetings:
            # Count participants
            p_stmt = select(func.count(MeetingParticipant.id)).where(MeetingParticipant.meeting_id == m.id)
            p_count = (await self.db.execute(p_stmt)).scalar() or 0

            resp = MeetingResponse.model_validate(m)
            resp.participants_count = p_count
            responses.append(resp)
        return responses

    async def get_meeting_detail(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
    ) -> MeetingDetailResponse:
        """Retrieve full meeting details with participants and sessions, enforcing ownership."""
        meeting = await self._get_user_meeting(user_id, meeting_id)

        # Load participants
        p_stmt = (
            select(MeetingParticipant)
            .where(MeetingParticipant.meeting_id == meeting_id)
            .order_by(MeetingParticipant.joined_at.asc())
        )
        participants = (await self.db.execute(p_stmt)).scalars().all()

        # Load sessions
        s_stmt = (
            select(MeetingSession)
            .where(MeetingSession.meeting_id == meeting_id)
            .order_by(MeetingSession.created_at.desc())
        )
        sessions = (await self.db.execute(s_stmt)).scalars().all()

        return MeetingDetailResponse(
            id=meeting.id,
            title=meeting.title,
            platform=meeting.platform,
            status=meeting.status,
            external_meeting_id=meeting.external_meeting_id,
            meeting_url=meeting.meeting_url,
            started_at=meeting.started_at,
            ended_at=meeting.ended_at,
            created_at=meeting.created_at,
            participants_count=len(participants),
            participants=[ParticipantResponse.model_validate(p) for p in participants],
            sessions=[SessionResponse.model_validate(s) for s in sessions],
        )

    async def connect_meeting(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
    ) -> ConnectMeetingResponse:
        """
        Connect to a meeting via the appropriate provider adapter.
        Spawns an active MeetingSession and marks the meeting as connected.
        """
        meeting = await self._get_user_meeting(user_id, meeting_id)
        provider = self.registry.get(meeting.platform)

        # Retrieve user's decrypted OAuth token if applicable
        token = await self.integration_service.get_decrypted_token(user_id, meeting.platform)

        # Connect via provider
        conn_status = await provider.connect_to_meeting(
            meeting_id=str(meeting.id),
            external_meeting_id=meeting.external_meeting_id or str(meeting.id),
            access_token=token,
        )

        now = datetime.now(timezone.utc)
        meeting.status = "connected"
        meeting.started_at = meeting.started_at or now

        # Create session record
        session = MeetingSession(
            meeting_id=meeting.id,
            session_status=conn_status.status.value,
            started_at=conn_status.started_at or now,
            provider_session_id=conn_status.session_id,
            metadata_json=json.dumps(conn_status.details),
        )
        self.db.add(session)
        await self.db.flush()

        # If Mock provider, seed initial Host participant
        if isinstance(provider, MockMeetingProvider):
            p_stmt = select(MeetingParticipant).where(
                MeetingParticipant.meeting_id == meeting.id,
                MeetingParticipant.role == "host",
            )
            existing_host = (await self.db.execute(p_stmt)).scalar_one_or_none()
            if not existing_host:
                host_p = MeetingParticipant(
                    meeting_id=meeting.id,
                    session_id=session.id,
                    external_user_id="mock-host-01",
                    display_name="Host (Organizer)",
                    email="organizer@meetmind.ai",
                    role="host",
                    is_speaking=False,
                )
                self.db.add(host_p)

        await self.db.commit()
        logger.info("Connected to meeting", meeting_id=str(meeting.id), session_id=conn_status.session_id)
        await self._publish_meeting_event(
            "meeting.started", str(meeting.id),
            {"status": meeting.status, "started_at": meeting.started_at.isoformat() if meeting.started_at else None},
        )

        return ConnectMeetingResponse(
            status=meeting.status,
            is_connected=conn_status.is_connected,
            session_id=conn_status.session_id,
            started_at=conn_status.started_at,
            details=conn_status.details,
        )

    async def disconnect_meeting(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
    ) -> ConnectMeetingResponse:
        """Disconnect media capture and mark active sessions as ended."""
        meeting = await self._get_user_meeting(user_id, meeting_id)
        provider = self.registry.get(meeting.platform)

        token = await self.integration_service.get_decrypted_token(user_id, meeting.platform)

        conn_status = await provider.disconnect_from_meeting(
            meeting_id=str(meeting.id),
            external_meeting_id=meeting.external_meeting_id or str(meeting.id),
            access_token=token,
        )

        now = datetime.now(timezone.utc)
        meeting.status = "completed"
        meeting.ended_at = now

        # Close all active sessions
        s_stmt = select(MeetingSession).where(
            MeetingSession.meeting_id == meeting.id,
            MeetingSession.session_status == "active",
        )
        sessions = (await self.db.execute(s_stmt)).scalars().all()
        for s in sessions:
            s.session_status = "ended"
            s.ended_at = now

        await self.db.commit()
        logger.info("Disconnected from meeting", meeting_id=str(meeting.id))
        await self._publish_meeting_event(
            "meeting.ended", str(meeting.id),
            {"status": meeting.status, "ended_at": meeting.ended_at.isoformat() if meeting.ended_at else None},
        )

        return ConnectMeetingResponse(
            status=meeting.status,
            is_connected=False,
            session_id=None,
            started_at=meeting.started_at,
            details=conn_status.details,
        )

    async def delete_meeting(self, user_id: uuid.UUID, meeting_id: uuid.UUID) -> None:
        """Delete a meeting and its transcript/history after stopping an active capture."""
        meeting = await self._get_user_meeting(user_id, meeting_id)
        if meeting.status in {"connected", "recording"}:
            await self.disconnect_meeting(user_id=user_id, meeting_id=meeting_id)
            meeting = await self._get_user_meeting(user_id, meeting_id)
        await self.db.delete(meeting)
        await self.db.commit()
        logger.info("Deleted meeting and saved history", meeting_id=str(meeting_id), user_id=str(user_id))

    async def get_meeting_status(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
    ) -> MeetingStatusResponse:
        """Return the current live connection status of a meeting."""
        meeting = await self._get_user_meeting(user_id, meeting_id)

        # Count active participants (left_at is NULL)
        p_stmt = select(func.count(MeetingParticipant.id)).where(
            MeetingParticipant.meeting_id == meeting.id,
            MeetingParticipant.left_at.is_(None),
        )
        active_count = (await self.db.execute(p_stmt)).scalar() or 0

        # Query latest active session
        s_stmt = (
            select(MeetingSession)
            .where(MeetingSession.meeting_id == meeting.id)
            .order_by(MeetingSession.created_at.desc())
        )
        latest_session = (await self.db.execute(s_stmt)).scalars().first()

        is_connected = meeting.status == "connected" and bool(
            latest_session and latest_session.session_status == "active"
        )

        return MeetingStatusResponse(
            meeting_id=meeting.id,
            status=meeting.status,
            is_connected=is_connected,
            session_id=latest_session.provider_session_id if latest_session else None,
            active_participants_count=active_count,
            started_at=meeting.started_at,
            ended_at=meeting.ended_at,
        )

    async def simulate_participant_joined(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
        request: SimulateParticipantRequest,
    ) -> ParticipantResponse:
        """Simulate an attendee joining an active mock meeting."""
        meeting = await self._get_user_meeting(user_id, meeting_id)
        if meeting.platform != "mock":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Participant simulation is only supported for Mock meetings.",
            )

        provider = self.registry.get("mock")
        assert isinstance(provider, MockMeetingProvider)

        # Call mock provider simulation
        evt = await provider.simulate_participant_joined(
            meeting_id=str(meeting.id),
            display_name=request.display_name,
            email=request.email,
            role=ParticipantRole(request.role.lower()) if request.role in ("host", "cohost", "attendee") else ParticipantRole.ATTENDEE,
        )

        # Record participant in DB
        participant = MeetingParticipant(
            meeting_id=meeting.id,
            external_user_id=evt.external_user_id,
            display_name=evt.display_name,
            email=evt.email,
            role=evt.role.value,
            is_speaking=False,
        )
        self.db.add(participant)

        # Record idempotent provider event
        await self.record_event(
            provider="mock",
            event_id=f"evt-join-{participant.external_user_id}-{int(time_ms())}",
            event_type="participant.joined",
            meeting_id=meeting.id,
            payload={
                "display_name": evt.display_name,
                "role": evt.role.value,
                "email": evt.email,
            },
        )

        await self.db.commit()
        await self.db.refresh(participant)
        await self._publish_meeting_event(
            "participant.joined", str(meeting.id),
            {"participant_id": str(participant.id), "display_name": participant.display_name,
             "role": participant.role},
        )
        return ParticipantResponse.model_validate(participant)

    async def simulate_participant_left(
        self,
        user_id: uuid.UUID,
        meeting_id: uuid.UUID,
        display_name: str,
    ) -> dict[str, str]:
        """Simulate an attendee leaving a mock meeting."""
        meeting = await self._get_user_meeting(user_id, meeting_id)
        if meeting.platform != "mock":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mock only")

        p_stmt = select(MeetingParticipant).where(
            MeetingParticipant.meeting_id == meeting.id,
            MeetingParticipant.display_name == display_name,
            MeetingParticipant.left_at.is_(None),
        )
        participant = (await self.db.execute(p_stmt)).scalars().first()
        if not participant:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Participant not found")

        now = datetime.now(timezone.utc)
        participant.left_at = now
        participant.is_speaking = False

        await self.record_event(
            provider="mock",
            event_id=f"evt-left-{participant.id}-{int(time_ms())}",
            event_type="participant.left",
            meeting_id=meeting.id,
            payload={"display_name": display_name},
        )

        await self.db.commit()
        await self._publish_meeting_event(
            "participant.left", str(meeting.id), {"display_name": display_name},
        )
        return {"message": f"{display_name} left the meeting"}

    @staticmethod
    async def _publish_meeting_event(event_type: str, meeting_id: str, payload: dict[str, Any]) -> None:
        """Publish committed meeting lifecycle changes to active status sockets."""
        try:
            from app.websockets.events import WebSocketEvent
            from app.websockets.manager import get_websocket_manager

            await get_websocket_manager().publish(
                WebSocketEvent(type=event_type, meeting_id=meeting_id, payload=payload)
            )
        except Exception as exc:
            logger.debug("Could not publish meeting lifecycle event", meeting_id=meeting_id, error=str(exc))

    async def record_event(
        self,
        provider: str,
        event_id: str,
        event_type: str,
        meeting_id: uuid.UUID | None,
        payload: dict[str, Any],
    ) -> bool:
        """
        Record a provider event with strict idempotency / replay protection.
        Returns True if newly inserted, False if duplicate skipped.
        """
        stmt = select(ProviderEvent).where(ProviderEvent.event_id == event_id)
        existing = (await self.db.execute(stmt)).scalar_one_or_none()
        if existing:
            logger.warning("Duplicate provider event received — idempotency enforced", event_id=event_id)
            return False

        event = ProviderEvent(
            provider=provider,
            event_id=event_id,
            event_type=event_type,
            meeting_id=meeting_id,
            raw_payload=json.dumps(payload),
        )
        self.db.add(event)
        return True

    async def _get_user_meeting(self, user_id: uuid.UUID, meeting_id: uuid.UUID) -> Meeting:
        """Enforces user-level authorization and ownership checks."""
        stmt = select(Meeting).where(Meeting.id == meeting_id)
        result = await self.db.execute(stmt)
        meeting = result.scalar_one_or_none()

        if not meeting:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meeting not found")

        if meeting.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this meeting resource.",
            )
        return meeting


def time_ms() -> float:
    return datetime.now(timezone.utc).timestamp() * 1000
