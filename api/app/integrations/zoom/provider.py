"""
Zoom Meeting Provider.
Implements the MeetingProvider interface for Zoom REST APIs, Webhook processing,
and RTMS (Real-Time Media Streaming) bot integration architecture.
"""

from datetime import datetime, timezone
from typing import Any
import uuid

import httpx

from app.core.config import settings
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
from app.integrations.exceptions import IntegrationError, MeetingNotFoundError
from app.integrations.zoom.oauth import ZoomOAuthClient
from app.integrations.zoom.webhooks import ZoomWebhookVerifier

ZOOM_API_BASE_URL = "https://api.zoom.us/v2"


class ZoomMeetingProvider(MeetingProvider):
    """
    Zoom integration provider.
    Handles OAuth, meeting metadata queries, webhook signatures, and RTMS stream hooks.
    """

    def __init__(self) -> None:
        self.oauth_client = ZoomOAuthClient()
        self.webhook_verifier = ZoomWebhookVerifier()

    @property
    def name(self) -> str:
        return "Zoom"

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.ZOOM

    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        return self.oauth_client.get_authorization_url(state=state, redirect_uri=redirect_uri)

    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        return await self.oauth_client.exchange_code(code=code, redirect_uri=redirect_uri)

    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        """Fetch real-time meeting details from Zoom API /v2/meetings/{meetingId}."""
        if not access_token:
            # Return baseline schema when token is absent (e.g. unauthenticated preview)
            return MeetingMetadata(
                external_meeting_id=external_meeting_id,
                title=f"Zoom Meeting ({external_meeting_id})",
                join_url=f"https://zoom.us/j/{external_meeting_id}",
            )

        headers = {"Authorization": f"Bearer {access_token}"}
        url = f"{ZOOM_API_BASE_URL}/meetings/{external_meeting_id}"

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers=headers)
            if response.status_code == 404:
                raise MeetingNotFoundError(f"Zoom meeting {external_meeting_id} not found.", provider="zoom")
            if response.status_code != 200:
                raise IntegrationError(f"Failed to fetch Zoom meeting: {response.text}", provider="zoom")
            data: dict[str, Any] = response.json()

        start_time = None
        if data.get("start_time"):
            try:
                start_time = datetime.fromisoformat(data["start_time"].replace("Z", "+00:00"))
            except ValueError:
                pass

        return MeetingMetadata(
            external_meeting_id=str(data.get("id", external_meeting_id)),
            title=data.get("topic", f"Zoom Meeting {external_meeting_id}"),
            join_url=data.get("join_url"),
            start_time=start_time,
            host_email=data.get("host_email"),
            passcode=data.get("password"),
            raw_metadata=data,
        )

    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        """
        Architecture hook for Zoom RTMS (Real-Time Media Streaming) and Recall/Recall-style bots.
        In Phase 3, this registers the RTMS media listener or dispatches the MeetMind recorder bot.
        """
        session_id = f"zm-sess-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)

        # Prepares session record
        return ConnectionStatus(
            is_connected=True,
            status=MeetingSessionStatus.ACTIVE,
            session_id=session_id,
            started_at=now,
            details={
                "provider": "zoom",
                "rtms_ready": True,
                "external_id": external_meeting_id,
            },
        )

    async def disconnect_from_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> ConnectionStatus:
        """Disconnects media capture session from Zoom."""
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.ENDED,
            details={"provider": "zoom", "disconnected_at": datetime.now(timezone.utc).isoformat()},
        )

    async def check_connection_status(
        self,
        meeting_id: str,
        external_meeting_id: str,
    ) -> ConnectionStatus:
        """Query Zoom meeting live status."""
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.PAUSED,
            details={"provider": "zoom"},
        )

    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        return self.webhook_verifier.verify_signature(headers=headers, body_bytes=body_bytes)

    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        """Map Zoom webhook payload to unified lifecycle or participant events."""
        event_name = payload.get("event")
        event_obj = payload.get("payload", {}).get("object", {})
        meeting_id = str(event_obj.get("id", ""))
        now = datetime.now(timezone.utc)

        if event_name == "meeting.started":
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_STARTED,
                provider="zoom",
                external_meeting_id=meeting_id,
                timestamp=now,
                details=event_obj,
            )
        elif event_name == "meeting.ended":
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_ENDED,
                provider="zoom",
                external_meeting_id=meeting_id,
                timestamp=now,
                details=event_obj,
            )
        elif event_name in ("meeting.participant_joined", "meeting.participant_jbh_joined"):
            participant = event_obj.get("participant", {})
            return MeetingParticipantEvent(
                event_type=MeetingEventType.PARTICIPANT_JOINED,
                provider="zoom",
                external_meeting_id=meeting_id,
                display_name=participant.get("user_name", "Zoom Attendee"),
                external_user_id=participant.get("user_id") or participant.get("id"),
                email=participant.get("email"),
                role=ParticipantRole.HOST if participant.get("is_host") else ParticipantRole.ATTENDEE,
                timestamp=now,
            )
        elif event_name == "meeting.participant_left":
            participant = event_obj.get("participant", {})
            return MeetingParticipantEvent(
                event_type=MeetingEventType.PARTICIPANT_LEFT,
                provider="zoom",
                external_meeting_id=meeting_id,
                display_name=participant.get("user_name", "Zoom Attendee"),
                external_user_id=participant.get("user_id") or participant.get("id"),
                email=participant.get("email"),
                timestamp=now,
            )
        return None
