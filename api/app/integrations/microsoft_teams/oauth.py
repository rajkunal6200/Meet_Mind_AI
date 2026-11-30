"""
Microsoft Teams OAuth 2.0 Client.
Handles Microsoft Identity Platform authorization URL generation and token exchange.
"""

from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.integrations.base import OAuthAuthorizationDetails, OAuthTokenResponse
from app.integrations.exceptions import OAuthError

TEAMS_DEFAULT_SCOPES = [
    "OnlineMeetings.Read",
    "OnlineMeetings.ReadWrite",
    "User.Read",
    "offline_access",
]


class MicrosoftTeamsOAuthClient:
    """Client for Microsoft Graph / Teams OAuth 2.0 flows."""

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        tenant_id: str | None = None,
    ):
        self.client_id = client_id or settings.TEAMS_CLIENT_ID
        self.client_secret = client_secret or settings.TEAMS_CLIENT_SECRET
        self.tenant_id = tenant_id or settings.TEAMS_TENANT_ID or "common"

    @property
    def authorize_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/authorize"

    @property
    def token_url(self) -> str:
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token"

    def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        if not self.client_id:
            raise OAuthError("Microsoft Teams Client ID is not configured.", provider="microsoft_teams")

        params = {
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": " ".join(TEAMS_DEFAULT_SCOPES),
            "state": state,
        }
        url = f"{self.authorize_url}?{urlencode(params)}"
        return OAuthAuthorizationDetails(
            authorization_url=url,
            state=state,
            provider="microsoft_teams",
        )

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        if not self.client_id or not self.client_secret:
            raise OAuthError("Microsoft Teams credentials are not configured.", provider="microsoft_teams")

        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "scope": " ".join(TEAMS_DEFAULT_SCOPES),
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                response = await client.post(self.token_url, data=data)
                if response.status_code != 200:
                    raise OAuthError(
                        f"Microsoft Teams token exchange failed: {response.text}",
                        provider="microsoft_teams",
                    )
                payload: dict[str, Any] = response.json()
            except httpx.RequestError as exc:
                raise OAuthError(f"Network error contacting Microsoft OAuth: {str(exc)}", provider="microsoft_teams")

        return OAuthTokenResponse(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            expires_in=payload.get("expires_in", 3600),
            scope=payload.get("scope"),
            token_type=payload.get("token_type", "Bearer"),
        )
