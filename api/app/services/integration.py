"""
Integration domain service: manages OAuth flows, state validation, and credential encryption.
"""

from datetime import datetime, timedelta, timezone
import json
import secrets
import time
from typing import Any
import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decrypt_token, encrypt_token
from app.db.redis import get_redis
from app.integrations.base import MeetingPlatform
from app.integrations.exceptions import InvalidOAuthStateError, OAuthError, ProviderNotFoundError
from app.integrations.registry import get_provider_registry
from app.models.meeting_integration import MeetingIntegration
from app.schemas.integration import ConnectResponse, IntegrationResponse, ProviderCatalogItem

logger = get_logger(__name__)

# Fallback in-memory state store when Redis is offline (e.g. unit tests)
_memory_oauth_states: dict[str, dict[str, Any]] = {}


class IntegrationService:
    """Handles OAuth connect authorization, callback processing, and encrypted storage."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.registry = get_provider_registry()

    async def initiate_connect(
        self,
        user_id: uuid.UUID,
        provider_name: str,
        redirect_uri: str,
    ) -> ConnectResponse:
        """
        Generate OAuth authorization URL with a cryptographically secure state token.
        Stores state with user_id and provider to prevent CSRF attacks.
        """
        provider = self.registry.get(provider_name)
        state = f"meetmind_state_{secrets.token_urlsafe(32)}"

        state_data = {
            "user_id": str(user_id),
            "provider": provider.platform.value,
            "redirect_uri": redirect_uri,
            "created_at": time.time(),
        }

        # Store state in Redis with 15-minute TTL, or fallback to in-memory store
        try:
            redis = await get_redis()
            await redis.setex(f"oauth_state:{state}", 900, json.dumps(state_data))
        except Exception:
            _memory_oauth_states[state] = state_data

        auth_details = await provider.get_authorization_url(state=state, redirect_uri=redirect_uri)

        logger.info("Initiated OAuth connect flow", user_id=str(user_id), provider=provider_name)
        return ConnectResponse(
            authorization_url=auth_details.authorization_url,
            state=state,
            provider=provider.platform.value,
        )

    async def handle_callback(
        self,
        provider_name: str,
        code: str,
        state: str,
        redirect_uri: str | None = None,
    ) -> MeetingIntegration:
        """
        Validate OAuth state (CSRF protection), exchange code for credentials,
        encrypt tokens with Fernet, and store or update the user's integration record.
        """
        # Validate state
        state_data: dict[str, Any] | None = None
        try:
            redis = await get_redis()
            raw = await redis.get(f"oauth_state:{state}")
            if raw:
                state_data = json.loads(raw)
                await redis.delete(f"oauth_state:{state}")
        except Exception:
            pass

        if not state_data:
            state_data = _memory_oauth_states.pop(state, None)

        if not state_data:
            raise InvalidOAuthStateError(
                "Invalid, expired, or missing OAuth state parameter. Request rejected for CSRF protection.",
                provider=provider_name,
            )

        expected_provider = state_data.get("provider", "").lower()
        if expected_provider != provider_name.lower():
            raise InvalidOAuthStateError("State provider mismatch.", provider=provider_name)

        user_id = uuid.UUID(state_data["user_id"])
        provider = self.registry.get(provider_name)
        effective_redirect_uri = redirect_uri or state_data.get("redirect_uri") or ""

        # Exchange authorization code for tokens
        token_response = await provider.handle_oauth_callback(code=code, redirect_uri=effective_redirect_uri)

        # Encrypt tokens (NEVER store plaintext in the database)
        access_token_enc = encrypt_token(token_response.access_token)
        refresh_token_enc = encrypt_token(token_response.refresh_token) if token_response.refresh_token else None

        token_expires_at = None
        if token_response.expires_in:
            token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=token_response.expires_in)

        # Check for existing integration to update or create
        stmt = select(MeetingIntegration).where(
            MeetingIntegration.user_id == user_id,
            MeetingIntegration.provider == provider.platform.value,
        )
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()

        if existing:
            existing.access_token_enc = access_token_enc or ""
            existing.refresh_token_enc = refresh_token_enc
            existing.token_expires_at = token_expires_at
            existing.scopes = token_response.scope
            existing.provider_account_id = token_response.account_id or existing.provider_account_id
            existing.provider_account_email = token_response.account_email or existing.provider_account_email
            existing.is_active = True
            integration = existing
        else:
            integration = MeetingIntegration(
                user_id=user_id,
                provider=provider.platform.value,
                access_token_enc=access_token_enc or "",
                refresh_token_enc=refresh_token_enc,
                token_expires_at=token_expires_at,
                scopes=token_response.scope,
                provider_account_id=token_response.account_id,
                provider_account_email=token_response.account_email,
                is_active=True,
            )
            self.db.add(integration)

        await self.db.commit()
        await self.db.refresh(integration)

        logger.info("Successfully connected meeting provider", user_id=str(user_id), provider=provider_name)
        return integration

    async def list_user_integrations(self, user_id: uuid.UUID) -> list[ProviderCatalogItem]:
        """List all supported platforms and their connection status for this user."""
        stmt = select(MeetingIntegration).where(
            MeetingIntegration.user_id == user_id,
            MeetingIntegration.is_active == True,  # noqa: E712
        )
        result = await self.db.execute(stmt)
        active_map = {integ.provider: integ for integ in result.scalars().all()}

        catalog: list[ProviderCatalogItem] = []
        for p in self.registry.list_available():
            # YouTube is a per-stream browser source, not an account-level OAuth integration.
            if p["platform"] == "youtube_live":
                continue
            connected_integ = active_map.get(p["platform"])
            catalog.append(
                ProviderCatalogItem(
                    id=p["id"],
                    name=p["name"],
                    platform=p["platform"],
                    is_mock=p["is_mock"],
                    is_connected=bool(connected_integ),
                    connected_account_email=connected_integ.provider_account_email if connected_integ else None,
                )
            )
        return catalog

    async def disconnect(self, user_id: uuid.UUID, provider_name: str) -> None:
        """Revoke and delete the user's connection to a platform."""
        provider = self.registry.get(provider_name)
        stmt = delete(MeetingIntegration).where(
            MeetingIntegration.user_id == user_id,
            MeetingIntegration.provider == provider.platform.value,
        )
        await self.db.execute(stmt)
        await self.db.commit()
        logger.info("Disconnected meeting provider", user_id=str(user_id), provider=provider_name)

    async def get_decrypted_token(self, user_id: uuid.UUID, provider_name: str) -> str | None:
        """Internal helper to retrieve decrypted access token for making authorized provider calls."""
        stmt = select(MeetingIntegration).where(
            MeetingIntegration.user_id == user_id,
            MeetingIntegration.provider == provider_name.lower(),
            MeetingIntegration.is_active == True,  # noqa: E712
        )
        result = await self.db.execute(stmt)
        integ = result.scalar_one_or_none()
        if not integ:
            return None
        return decrypt_token(integ.access_token_enc)
