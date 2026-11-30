"""
Functional Mock Meeting Provider.
Allows local development, simulation, and automated test execution of the entire
meeting lifecycle (connect, join participants, media events, disconnect) without paid credentials.
"""

from datetime import datetime, timezone
import secrets
from typing import Any
import uuid

from app.integrations.base import (
    ConnectionStatus,
    MeetingEventType,
    MeetingLifecycleEvent,
    MeetingMetadata,
    MeetingParticipantEvent,
    MeetingPlatform,
    MeetingProvider,
    MeetingSessionStatus,
    OAuthAuthorizationDetails,
    OAuthTokenResponse,
    ParticipantRole,
)


class MockMeetingProvider(MeetingProvider):
    """
    In-memory stateful mock meeting provider.
    Maintains simulated active meetings, sessions, and participants.
    """

    def __init__(self) -> None:
        # active_meetings: external_meeting_id -> dict of state
        self._meetings: dict[str, dict[str, Any]] = {}
        # active_sessions: meeting_id -> session_dict
        self._sessions: dict[str, dict[str, Any]] = {}
        # active_participants: meeting_id -> list of participant dicts
        self._participants: dict[str, list[dict[str, Any]]] = {}

    @property
    def name(self) -> str:
        return "Mock Meeting Provider"

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.MOCK

    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        """Simulates OAuth authorization by returning a local callback URL with the state parameter."""
        callback_url = f"{redirect_uri}?code=mock_auth_code_{secrets.token_hex(8)}&state={state}"
        return OAuthAuthorizationDetails(
            authorization_url=callback_url,
            state=state,
            provider="mock",
        )

    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        """Generates realistic mock OAuth credentials."""
        return OAuthTokenResponse(
            access_token=f"mock_access_token_{secrets.token_urlsafe(32)}",
            refresh_token=f"mock_refresh_token_{secrets.token_urlsafe(32)}",
            expires_in=3600,
            scope="meeting:read meeting:write",
            token_type="Bearer",
            account_id="mock_user_account_001",
            account_email="dev.tester@meetmind.local",
        )

    async def create_mock_meeting(
        self,
        title: str = "Weekly Architecture Sync",
        host_email: str = "alex@meetmind.ai",
    ) -> MeetingMetadata:
        """Helper to create and register a simulated meeting."""
        external_id = f"mock-meet-{secrets.token_hex(4)}"
        now = datetime.now(timezone.utc)

        metadata = MeetingMetadata(
            external_meeting_id=external_id,
            title=title,
            join_url=f"https://mock.meetmind.ai/join/{external_id}",
            start_time=now,
            host_email=host_email,
            passcode="123456",
            raw_metadata={"simulated": True, "created_at": now.isoformat()},
        )

        self._meetings[external_id] = {
            "metadata": metadata,
            "status": MeetingSessionStatus.ENDED,
        }
        return metadata

    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        """Retrieve simulated meeting metadata."""
        if external_meeting_id in self._meetings:
            return self._meetings[external_meeting_id]["metadata"]

        # If not already created, synthesize one dynamically
        metadata = MeetingMetadata(
            external_meeting_id=external_meeting_id,
            title=f"Mock Session ({external_meeting_id})",
            join_url=f"https://mock.meetmind.ai/join/{external_meeting_id}",
            start_time=datetime.now(timezone.utc),
            host_email="host@meetmind.local",
            passcode="mockpass",
            raw_metadata={"simulated": True, "auto_generated": True},
        )
        self._meetings[external_meeting_id] = {
            "metadata": metadata,
            "status": MeetingSessionStatus.ENDED,
        }
        return metadata

    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        """Simulate establishing media stream connection to a mock meeting."""
        session_id = f"mock-sess-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)

        self._sessions[meeting_id] = {
            "session_id": session_id,
            "external_meeting_id": external_meeting_id,
            "status": MeetingSessionStatus.ACTIVE,
            "started_at": now,
        }

        # Initialize default host participant
        self._participants[meeting_id] = [
            {
                "external_user_id": "mock-usr-host",
                "display_name": "Host (Alex)",
                "email": "host@meetmind.local",
                "role": ParticipantRole.HOST,
                "joined_at": now,
                "is_speaking": False,
            }
        ]

        if external_meeting_id in self._meetings:
            self._meetings[external_meeting_id]["status"] = MeetingSessionStatus.ACTIVE

        return ConnectionStatus(
            is_connected=True,
            status=MeetingSessionStatus.ACTIVE,
            session_id=session_id,
            started_at=now,
            details={"audio_capture": "active", "channels": 2, "sample_rate": 16000},
        )

    async def disconnect_from_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> ConnectionStatus:
        """Simulate gracefully disconnecting from the meeting."""
        session_info = self._sessions.get(meeting_id, {})
        session_id = session_info.get("session_id")
        started_at = session_info.get("started_at")

        self._sessions[meeting_id] = {
            "session_id": session_id,
            "external_meeting_id": external_meeting_id,
            "status": MeetingSessionStatus.ENDED,
            "started_at": started_at,
            "ended_at": datetime.now(timezone.utc),
        }

        if external_meeting_id in self._meetings:
            self._meetings[external_meeting_id]["status"] = MeetingSessionStatus.ENDED

        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.ENDED,
            session_id=session_id,
            started_at=started_at,
            details={"reason": "user_initiated_disconnect"},
        )

    async def check_connection_status(
        self,
        meeting_id: str,
        external_meeting_id: str,
    ) -> ConnectionStatus:
        """Check live connection state in memory."""
        session_info = self._sessions.get(meeting_id)
        if not session_info:
            return ConnectionStatus(
                is_connected=False,
                status=MeetingSessionStatus.ENDED,
            )

        status = session_info.get("status", MeetingSessionStatus.ENDED)
        return ConnectionStatus(
            is_connected=(status == MeetingSessionStatus.ACTIVE),
            status=status,
            session_id=session_info.get("session_id"),
            started_at=session_info.get("started_at"),
            details={"provider": "mock"},
        )

    # ── Simulation helper methods ─────────────────────────────────────────────

    async def simulate_participant_joined(
        self,
        meeting_id: str,
        display_name: str,
        email: str | None = None,
        role: ParticipantRole = ParticipantRole.ATTENDEE,
    ) -> MeetingParticipantEvent:
        """Simulate an attendee joining an active meeting."""
        ext_user_id = f"mock-usr-{secrets.token_hex(4)}"
        now = datetime.now(timezone.utc)
        part = {
            "external_user_id": ext_user_id,
            "display_name": display_name,
            "email": email or f"{display_name.lower().replace(' ', '.')}@example.com",
            "role": role,
            "joined_at": now,
            "is_speaking": False,
        }

        if meeting_id not in self._participants:
            self._participants[meeting_id] = []
        self._participants[meeting_id].append(part)

        return MeetingParticipantEvent(
            event_type=MeetingEventType.PARTICIPANT_JOINED,
            provider="mock",
            external_meeting_id=self._sessions.get(meeting_id, {}).get("external_meeting_id", "mock-001"),
            display_name=display_name,
            external_user_id=ext_user_id,
            email=part["email"],
            role=role,
            timestamp=now,
        )

    async def simulate_participant_left(
        self,
        meeting_id: str,
        display_name: str,
    ) -> MeetingParticipantEvent | None:
        """Simulate an attendee leaving the meeting."""
        participants = self._participants.get(meeting_id, [])
        for i, p in enumerate(participants):
            if p["display_name"].lower() == display_name.lower():
                removed = participants.pop(i)
                return MeetingParticipantEvent(
                    event_type=MeetingEventType.PARTICIPANT_LEFT,
                    provider="mock",
                    external_meeting_id=self._sessions.get(meeting_id, {}).get("external_meeting_id", "mock-001"),
                    display_name=removed["display_name"],
                    external_user_id=removed["external_user_id"],
                    email=removed["email"],
                    role=removed["role"],
                    timestamp=datetime.now(timezone.utc),
                )
        return None

    async def simulate_speaking_event(
        self,
        meeting_id: str,
        display_name: str,
        is_speaking: bool,
    ) -> MeetingParticipantEvent | None:
        """Simulate active speaker detection event."""
        participants = self._participants.get(meeting_id, [])
        for p in participants:
            if p["display_name"].lower() == display_name.lower():
                p["is_speaking"] = is_speaking
                return MeetingParticipantEvent(
                    event_type=MeetingEventType.SPEAKER_ACTIVE,
                    provider="mock",
                    external_meeting_id=self._sessions.get(meeting_id, {}).get("external_meeting_id", "mock-001"),
                    display_name=p["display_name"],
                    external_user_id=p["external_user_id"],
                    email=p["email"],
                    role=p["role"],
                    timestamp=datetime.now(timezone.utc),
                    is_speaking=is_speaking,
                )
        return None

    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        """Always verifies true in mock mode, or checks x-mock-signature header."""
        return headers.get("x-mock-signature") != "invalid"

    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        """Parse simulated mock webhook payload."""
        event_name = payload.get("event")
        now = datetime.now(timezone.utc)
        if event_name == "meeting.started":
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_STARTED,
                provider="mock",
                external_meeting_id=payload.get("meeting_id", "mock-001"),
                timestamp=now,
                details=payload.get("data", {}),
            )
        elif event_name == "meeting.ended":
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_ENDED,
                provider="mock",
                external_meeting_id=payload.get("meeting_id", "mock-001"),
                timestamp=now,
                details=payload.get("data", {}),
            )
        elif event_name == "participant.joined":
            p_data = payload.get("participant", {})
            return MeetingParticipantEvent(
                event_type=MeetingEventType.PARTICIPANT_JOINED,
                provider="mock",
                external_meeting_id=payload.get("meeting_id", "mock-001"),
                display_name=p_data.get("name", "Guest"),
                email=p_data.get("email"),
                timestamp=now,
            )
        return None
