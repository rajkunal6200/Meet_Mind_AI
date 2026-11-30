"""Browser-mediated YouTube Live source (no account OAuth required)."""

from datetime import datetime, timezone
from typing import Any

from app.integrations.base import (
    ConnectionStatus,
    MeetingMetadata,
    MeetingParticipantEvent,
    MeetingLifecycleEvent,
    MeetingPlatform,
    MeetingProvider,
    MeetingSessionStatus,
    OAuthAuthorizationDetails,
    OAuthTokenResponse,
)
from app.integrations.exceptions import OAuthError


class YouTubeLiveProvider(MeetingProvider):
    """Tracks a user-selected YouTube stream while the browser shares tab audio."""

    @property
    def name(self) -> str:
        return "YouTube Live Capture"

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.YOUTUBE_LIVE

    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        raise OAuthError("YouTube Live uses a stream URL and browser audio permission, not account OAuth.", provider="youtube_live")

    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        raise OAuthError("YouTube Live does not use OAuth callbacks.", provider="youtube_live")

    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        return MeetingMetadata(
            external_meeting_id=external_meeting_id,
            title=f"YouTube Live · {external_meeting_id}",
            join_url=f"https://www.youtube.com/watch?v={external_meeting_id}",
        )

    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        return ConnectionStatus(
            is_connected=True,
            status=MeetingSessionStatus.ACTIVE,
            session_id=f"youtube-live-{meeting_id[:8]}",
            started_at=datetime.now(timezone.utc),
            details={
                "provider": "youtube_live",
                "method": "browser_tab_audio",
                "video_id": external_meeting_id,
                "audio_capture_requires_browser_permission": True,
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
            details={"provider": "youtube_live", "video_id": external_meeting_id},
        )

    async def check_connection_status(self, meeting_id: str, external_meeting_id: str) -> ConnectionStatus:
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.ENDED,
            details={"provider": "youtube_live", "video_id": external_meeting_id},
        )

    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        return False

    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        return None
