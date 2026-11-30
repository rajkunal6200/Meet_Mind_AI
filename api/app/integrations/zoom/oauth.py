"""
Zoom OAuth 2.0 Client.
Handles authorization URL generation, code exchange, and token refresh
using official Zoom OAuth endpoints.
"""

import base64
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.integrations.base import OAuthAuthorizationDetails, OAuthTokenResponse
from app.integrations.exceptions import OAuthError

ZOOM_OAUTH_AUTHORIZE_URL = "https://zoom.us/oauth/authorize"
ZOOM_OAUTH_TOKEN_URL = "https://zoom.us/oauth/token"
ZOOM_DEFAULT_SCOPES = [
    "meeting:read",
    "meeting:write",
    "user:read",
]


class ZoomOAuthClient:
    """Client for Zoom User and Server-to-Server OAuth 2.0 flows."""

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
    ):
        self.client_id = client_id or settings.ZOOM_CLIENT_ID
        self.client_secret = client_secret or settings.ZOOM_CLIENT_SECRET

    def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        """Constructs the Zoom OAuth 2.0 authorization URL."""
        if not self.client_id:
            raise OAuthError("Zoom Client ID is not configured.", provider="zoom")

        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "state": state,
        }
        url = f"{ZOOM_OAUTH_AUTHORIZE_URL}?{urlencode(params)}"
        return OAuthAuthorizationDetails(
            authorization_url=url,
            state=state,
            provider="zoom",
        )

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        """Exchanges an authorization code for Zoom access and refresh tokens."""
        if not self.client_id or not self.client_secret:
            raise OAuthError("Zoom credentials are not configured.", provider="zoom")

        auth_header = base64.b64encode(f"{self.client_id}:{self.client_secret}".encode()).decode()
        headers = {
            "Authorization": f"Basic {auth_header}",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                response = await client.post(ZOOM_OAUTH_TOKEN_URL, headers=headers, data=data)
                if response.status_code != 200:
                    raise OAuthError(
                        f"Zoom token exchange failed: {response.text}",
                        provider="zoom",
                        details={"status": response.status_code},
                    )
                payload: dict[str, Any] = response.json()
            except httpx.RequestError as exc:
                raise OAuthError(f"Network error contacting Zoom OAuth: {str(exc)}", provider="zoom")

        return OAuthTokenResponse(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            expires_in=payload.get("expires_in", 3600),
            scope=payload.get("scope"),
            token_type=payload.get("token_type", "Bearer"),
        )
