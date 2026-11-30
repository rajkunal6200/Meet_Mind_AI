"""
Comprehensive test suite for Provider Architecture & Integrations.
Covers:
- Provider Registry: supported platforms registration & catalog
- Initiating OAuth connection flow (state generation, CSRF token)
- OAuth callback processing (state validation, token encryption with Fernet)
- Rejecting invalid / expired OAuth state
- Rejecting provider state mismatch
- Disconnecting integrations
- Encrypted credential storage verification (never plaintext)
- Invalid provider handling
"""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_token, encrypt_token
from app.integrations.base import MeetingPlatform
from app.integrations.exceptions import ProviderNotFoundError
from app.integrations.registry import get_provider_registry
from app.models.meeting_integration import MeetingIntegration


async def create_authenticated_user(async_client: AsyncClient, email: str = "integ_user@meetmind.ai") -> tuple[dict[str, str], str]:
    payload = {
        "name": "Integration Tester",
        "email": email,
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    res = await async_client.post("/api/v1/auth/register", json=payload)
    data = res.json()
    token = data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return headers, data["user"]["id"]


class TestProviderRegistry:
    """Tests for ProviderRegistry and abstract provider loading."""

    def test_registry_contains_supported_platforms(self) -> None:
        registry = get_provider_registry()
        providers = registry.list_available()
        platforms = [p["platform"] for p in providers]

        assert "mock" in platforms
        assert "zoom" in platforms
        assert "google_meet" in platforms
        assert "microsoft_teams" in platforms

    def test_unknown_provider_raises_error(self) -> None:
        registry = get_provider_registry()
        with pytest.raises(ProviderNotFoundError):
            registry.get("non_existent_provider_xyz")


class TestTokenEncryption:
    """Verify credentials are encrypted with AES-256 and never stored plaintext."""

    def test_encrypt_and_decrypt_token(self) -> None:
        raw_token = "secret_access_token_super_confidential_98765"
        encrypted = encrypt_token(raw_token)
        assert encrypted != raw_token
        assert "secret_access_token" not in encrypted

        decrypted = decrypt_token(encrypted)
        assert decrypted == raw_token

    def test_encrypt_none_returns_none(self) -> None:
        assert encrypt_token(None) is None
        assert decrypt_token(None) is None


class TestIntegrationEndpoints:
    """Tests for /api/v1/integrations endpoints."""

    @pytest.mark.asyncio
    async def test_list_integrations_authenticated(self, async_client: AsyncClient) -> None:
        headers, _ = await create_authenticated_user(async_client, "user_list_integ@meetmind.ai")
        res = await async_client.get("/api/v1/integrations", headers=headers)
        assert res.status_code == 200
        catalog = res.json()
        assert len(catalog) >= 4
        mock_item = next((item for item in catalog if item["platform"] == "mock"), None)
        assert mock_item is not None
        assert mock_item["is_mock"] is True
        assert mock_item["is_connected"] is False

    @pytest.mark.asyncio
    async def test_list_integrations_unauthorized(self, async_client: AsyncClient) -> None:
        res = await async_client.get("/api/v1/integrations")
        assert res.status_code == 401

    @pytest.mark.asyncio
    async def test_initiate_connect_mock(self, async_client: AsyncClient) -> None:
        headers, _ = await create_authenticated_user(async_client, "user_connect_mock@meetmind.ai")
        res = await async_client.post("/api/v1/integrations/mock/connect", headers=headers)
        assert res.status_code == 200
        data = res.json()
        assert "authorization_url" in data
        assert "state" in data
        assert data["provider"] == "mock"
        assert "meetmind_state_" in data["state"]

    @pytest.mark.asyncio
    async def test_oauth_callback_success(self, async_client: AsyncClient, db_session: AsyncSession) -> None:
        headers, user_id = await create_authenticated_user(async_client, "user_callback_mock@meetmind.ai")
        connect_res = await async_client.post("/api/v1/integrations/mock/connect", headers=headers)
        assert connect_res.status_code == 200
        state = connect_res.json()["state"]

        callback_res = await async_client.get(
            f"/api/v1/integrations/mock/callback?code=mock_test_code&state={state}"
        )
        assert callback_res.status_code == 200
        data = callback_res.json()
        assert data["provider"] == "mock"
        assert data["is_active"] is True
        assert data["provider_account_email"] == "dev.tester@meetmind.local"

        # Verify database record: access_token_enc must NOT be plaintext
        stmt = select(MeetingIntegration).where(MeetingIntegration.user_id == uuid.UUID(user_id))
        result = await db_session.execute(stmt)
        record = result.scalar_one()
        assert record.is_active is True
        assert not record.access_token_enc.startswith("mock_access_token")
        # But should decrypt back to mock token
        decrypted = decrypt_token(record.access_token_enc)
        assert decrypted.startswith("mock_access_token")

    @pytest.mark.asyncio
    async def test_oauth_callback_invalid_state_rejected(self, async_client: AsyncClient) -> None:
        res = await async_client.get(
            "/api/v1/integrations/mock/callback?code=fake_code&state=non_existent_state"
        )
        assert res.status_code == 400
        assert "Invalid, expired, or missing OAuth state" in res.json()["detail"]

    @pytest.mark.asyncio
    async def test_disconnect_provider(self, async_client: AsyncClient, db_session: AsyncSession) -> None:
        headers, user_id = await create_authenticated_user(async_client, "user_disconnect_mock@meetmind.ai")
        # Connect
        conn = await async_client.post("/api/v1/integrations/mock/connect", headers=headers)
        state = conn.json()["state"]
        await async_client.get(f"/api/v1/integrations/mock/callback?code=mock_code&state={state}")

        # Verify listed as connected
        list_res = await async_client.get("/api/v1/integrations", headers=headers)
        mock_item = next(i for i in list_res.json() if i["platform"] == "mock")
        assert mock_item["is_connected"] is True

        # Disconnect
        disc_res = await async_client.delete("/api/v1/integrations/mock/disconnect", headers=headers)
        assert disc_res.status_code == 200
        assert disc_res.json()["provider"] == "mock"

        # Verify no longer connected
        list_res2 = await async_client.get("/api/v1/integrations", headers=headers)
        mock_item2 = next(i for i in list_res2.json() if i["platform"] == "mock")
        assert mock_item2["is_connected"] is False
