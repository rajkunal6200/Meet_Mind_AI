"""
Google Meet OAuth 2.0 Client.
Handles authorization URL generation and token exchange for Google Workspace Meet APIs.
"""

from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.integrations.base import OAuthAuthorizationDetails, OAuthTokenResponse
from app.integrations.exceptions import OAuthError

GOOGLE_OAUTH_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"

GOOGLE_MEET_DEFAULT_SCOPES = [
    "https://www.googleapis.com/auth/meetings.space.readonly",
    "https://www.googleapis.com/auth/meetings.space.created",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "openid",
]


class GoogleMeetOAuthClient:
    """Client for Google OAuth 2.0 flows."""

    def __init__(self, client_id: str | None = None, client_secret: str | None = None):
        self.client_id = client_id or settings.GOOGLE_MEET_CLIENT_ID
        self.client_secret = client_secret or settings.GOOGLE_MEET_CLIENT_SECRET

    def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        if not self.client_id:
            raise OAuthError("Google Meet Client ID is not configured.", provider="google_meet")

        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(GOOGLE_MEET_DEFAULT_SCOPES),
            "state": state,
            "access_type": "offline",
            "prompt": "consent",
        }
        url = f"{GOOGLE_OAUTH_AUTHORIZE_URL}?{urlencode(params)}"
        return OAuthAuthorizationDetails(
            authorization_url=url,
            state=state,
            provider="google_meet",
        )

    async def exchange_code(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        if not self.client_id or not self.client_secret:
            raise OAuthError("Google Meet credentials are not configured.", provider="google_meet")

        data = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }

        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                response = await client.post(GOOGLE_OAUTH_TOKEN_URL, data=data)
                if response.status_code != 200:
                    raise OAuthError(
                        f"Google Meet token exchange failed: {response.text}",
                        provider="google_meet",
                    )
                payload: dict[str, Any] = response.json()
            except httpx.RequestError as exc:
                raise OAuthError(f"Network error contacting Google OAuth: {str(exc)}", provider="google_meet")

        return OAuthTokenResponse(
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            expires_in=payload.get("expires_in", 3600),
            scope=payload.get("scope"),
            token_type=payload.get("token_type", "Bearer"),
        )
