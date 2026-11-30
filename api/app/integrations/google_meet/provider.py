"""
Google Meet Provider.
Connects with Google Meet REST API (spaces, conference records) and documents
enterprise restrictions and Google Workspace Events API requirements.
"""

from datetime import datetime, timezone
from typing import Any
import uuid

import httpx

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
)
from app.integrations.exceptions import IntegrationError, MeetingNotFoundError
from app.integrations.google_meet.oauth import GoogleMeetOAuthClient

GOOGLE_MEET_API_BASE_URL = "https://meet.googleapis.com/v2"


class GoogleMeetProvider(MeetingProvider):
    """
    Google Meet Integration Provider.

    API Architectural Context:
    - Metadata & Spaces: Google Meet REST API (v2) provides space resource management and meeting records.
    - Media Access Limitations: Unlike Zoom RTMS, Google Meet does not provide a direct public WebSocket/RTMS audio feed.
      Streaming raw audio requires:
        1. Google Meet Media API (currently in Developer Preview, requiring Google Partner allowlisting), OR
        2. WebRTC Virtual Participant bot (Chrome/Puppeteer with fake media sinks), OR
        3. Google Workspace Events API with Cloud Pub/Sub webhooks for lifecycle metadata.
    """

    def __init__(self) -> None:
        self.oauth_client = GoogleMeetOAuthClient()

    @property
    def name(self) -> str:
        return "Google Meet"

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.GOOGLE_MEET

    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        return self.oauth_client.get_authorization_url(state=state, redirect_uri=redirect_uri)

    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        return await self.oauth_client.exchange_code(code=code, redirect_uri=redirect_uri)

    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        """Fetch space details from Google Meet REST API."""
        if not access_token:
            return MeetingMetadata(
                external_meeting_id=external_meeting_id,
                title=f"Google Meet ({external_meeting_id})",
                join_url=f"https://meet.google.com/{external_meeting_id}",
            )

        # Standard space lookup: spaces/{spaceId}
        space_id = external_meeting_id.replace("spaces/", "")
        url = f"{GOOGLE_MEET_API_BASE_URL}/spaces/{space_id}"
        headers = {"Authorization": f"Bearer {access_token}"}

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers=headers)
            if response.status_code == 404:
                raise MeetingNotFoundError(f"Google Meet space {external_meeting_id} not found.", provider="google_meet")
            if response.status_code != 200:
                # Return fallback if developer scopes are restricted
                return MeetingMetadata(
                    external_meeting_id=external_meeting_id,
                    title=f"Google Meet Space ({space_id})",
                    join_url=f"https://meet.google.com/{space_id}",
                    raw_metadata={"note": "Space metadata query requires Google Workspace Meet API enabled."},
                )
            data: dict[str, Any] = response.json()

        return MeetingMetadata(
            external_meeting_id=space_id,
            title=data.get("meetingCode", f"Google Meet {space_id}"),
            join_url=data.get("meetingUri", f"https://meet.google.com/{space_id}"),
            raw_metadata=data,
        )

    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        """Initiates meeting session state tracking."""
        session_id = f"gmeet-sess-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        return ConnectionStatus(
            is_connected=True,
            status=MeetingSessionStatus.ACTIVE,
            session_id=session_id,
            started_at=now,
            details={
                "provider": "google_meet",
                "method": "workspace_events_or_bot",
                "external_id": external_meeting_id,
            },
        )

    async def disconnect_from_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> ConnectionStatus:
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.ENDED,
            details={"provider": "google_meet"},
        )

    async def check_connection_status(
        self,
        meeting_id: str,
        external_meeting_id: str,
    ) -> ConnectionStatus:
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.PAUSED,
            details={"provider": "google_meet"},
        )

    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        # Google Workspace Events with Cloud Pub/Sub uses JWT bearer token in Authorization header
        auth_header = headers.get("authorization", "")
        return bool(auth_header.startswith("Bearer "))

    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        """Parses Google Workspace Events notifications (Pub/Sub message)."""
        event_type_str = payload.get("eventType", "")
        now = datetime.now(timezone.utc)

        if "conferenceRecord.started" in event_type_str:
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_STARTED,
                provider="google_meet",
                external_meeting_id=payload.get("space", {}).get("name", ""),
                timestamp=now,
                details=payload,
            )
        elif "conferenceRecord.ended" in event_type_str:
            return MeetingLifecycleEvent(
                event_type=MeetingEventType.MEETING_ENDED,
                provider="google_meet",
                external_meeting_id=payload.get("space", {}).get("name", ""),
                timestamp=now,
                details=payload,
            )
        return None
