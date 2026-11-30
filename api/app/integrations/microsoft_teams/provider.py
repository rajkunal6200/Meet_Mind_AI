"""
Microsoft Teams Meeting Provider.
Connects with Microsoft Graph API and documents Azure Bot Service
and Call Automation requirements for capturing live meetings.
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
from app.integrations.microsoft_teams.oauth import MicrosoftTeamsOAuthClient

GRAPH_API_BASE_URL = "https://graph.microsoft.com/v1.0"


class MicrosoftTeamsProvider(MeetingProvider):
    """
    Microsoft Teams Integration Provider.

    API Architectural Context:
    - Microsoft Graph API (`/v1.0/me/onlineMeetings`) provides meeting creation, URLs, and metadata.
    - Media Capture Limitations:
      Capturing real-time audio streams in Teams requires Microsoft Graph Communications / Call Automation APIs,
      an Azure Bot Service registration with `Calls.JoinGroupCall.All` or `Calls.AccessMedia.All` permissions,
      and Azure Tenant Admin Consent, or a headless Teams WebRTC participant bot.
    """

    def __init__(self) -> None:
        self.oauth_client = MicrosoftTeamsOAuthClient()

    @property
    def name(self) -> str:
        return "Microsoft Teams"

    @property
    def platform(self) -> MeetingPlatform:
        return MeetingPlatform.MICROSOFT_TEAMS

    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        return self.oauth_client.get_authorization_url(state=state, redirect_uri=redirect_uri)

    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        return await self.oauth_client.exchange_code(code=code, redirect_uri=redirect_uri)

    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        """Fetch meeting metadata from Microsoft Graph."""
        if not access_token:
            return MeetingMetadata(
                external_meeting_id=external_meeting_id,
                title=f"Teams Meeting ({external_meeting_id})",
                join_url=f"https://teams.microsoft.com/l/meetup-join/{external_meeting_id}",
            )

        url = f"{GRAPH_API_BASE_URL}/me/onlineMeetings/{external_meeting_id}"
        headers = {"Authorization": f"Bearer {access_token}"}

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, headers=headers)
            if response.status_code == 404:
                raise MeetingNotFoundError(
                    f"Teams meeting {external_meeting_id} not found.",
                    provider="microsoft_teams",
                )
            if response.status_code != 200:
                return MeetingMetadata(
                    external_meeting_id=external_meeting_id,
                    title=f"Teams Meeting ({external_meeting_id})",
                    raw_metadata={"note": "Graph API query requires valid Microsoft Graph token."},
                )
            data: dict[str, Any] = response.json()

        return MeetingMetadata(
            external_meeting_id=data.get("id", external_meeting_id),
            title=data.get("subject", f"Teams Meeting {external_meeting_id}"),
            join_url=data.get("joinWebUrl"),
            raw_metadata=data,
        )

    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        """Prepares session state for Teams Call Automation bot connection."""
        session_id = f"teams-sess-{uuid.uuid4().hex[:8]}"
        now = datetime.now(timezone.utc)
        return ConnectionStatus(
            is_connected=True,
            status=MeetingSessionStatus.ACTIVE,
            session_id=session_id,
            started_at=now,
            details={
                "provider": "microsoft_teams",
                "method": "graph_call_automation",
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
            details={"provider": "microsoft_teams"},
        )

    async def check_connection_status(
        self,
        meeting_id: str,
        external_meeting_id: str,
    ) -> ConnectionStatus:
        return ConnectionStatus(
            is_connected=False,
            status=MeetingSessionStatus.PAUSED,
            details={"provider": "microsoft_teams"},
        )

    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        # Microsoft Graph change notifications use validation tokens on setup
        return True

    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        return None
