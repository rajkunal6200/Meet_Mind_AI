"""
Comprehensive test suite for MeetMind AI Authentication & User Management.
Covers:
- Registration (success, duplicate email, password validation)
- Login (success, invalid password, nonexistent email)
- JWT generation & validation
- Expired token handling
- Refresh token rotation
- Refresh token reuse detection & revocation
- Logout
- Protected endpoint /auth/me access control
"""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from httpx import AsyncClient
from jose import jwt
from sqlalchemy import select

from app.core.config import settings
from app.core.security import create_access_token, hash_token, verify_password
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User


class TestUserRegistration:
    """Tests for POST /api/v1/auth/register."""

    @pytest.mark.asyncio
    async def test_register_success(self, async_client: AsyncClient) -> None:
        payload = {
            "name": "Sarah Connor",
            "email": "sarah@meetmind.ai",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }
        response = await async_client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 201

        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert data["user"]["email"] == "sarah@meetmind.ai"
        assert data["user"]["full_name"] == "Sarah Connor"
        assert "hashed_password" not in data["user"]

    @pytest.mark.asyncio
    async def test_register_duplicate_email_rejected(self, async_client: AsyncClient) -> None:
        payload = {
            "name": "John Doe",
            "email": "duplicate@meetmind.ai",
            "password": "SecurePassword1!",
            "confirm_password": "SecurePassword1!",
        }
        first = await async_client.post("/api/v1/auth/register", json=payload)
        assert first.status_code == 201

        # Second registration with same email (even with case difference)
        duplicate_payload = {
            **payload,
            "email": "DUPLICATE@meetmind.ai",
        }
        second = await async_client.post("/api/v1/auth/register", json=duplicate_payload)
        assert second.status_code == 409
        assert "already exists" in second.json()["detail"]

    @pytest.mark.asyncio
    async def test_register_password_mismatch(self, async_client: AsyncClient) -> None:
        payload = {
            "name": "Mismatch Tester",
            "email": "mismatch@meetmind.ai",
            "password": "Password123!",
            "confirm_password": "DifferentPassword123!",
        }
        response = await async_client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_register_weak_password(self, async_client: AsyncClient) -> None:
        payload = {
            "name": "Short Password",
            "email": "weak@meetmind.ai",
            "password": "short",
            "confirm_password": "short",
        }
        response = await async_client.post("/api/v1/auth/register", json=payload)
        assert response.status_code == 422


class TestUserLogin:
    """Tests for POST /api/v1/auth/login."""

    @pytest.mark.asyncio
    async def test_login_success(self, async_client: AsyncClient) -> None:
        # Register first
        reg_payload = {
            "name": "Alice Smith",
            "email": "alice@meetmind.ai",
            "password": "ValidPassword99!",
            "confirm_password": "ValidPassword99!",
        }
        await async_client.post("/api/v1/auth/register", json=reg_payload)

        # Login
        login_payload = {
            "email": "alice@meetmind.ai",
            "password": "ValidPassword99!",
        }
        response = await async_client.post("/api/v1/auth/login", json=login_payload)
        assert response.status_code == 200

        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["user"]["email"] == "alice@meetmind.ai"

    @pytest.mark.asyncio
    async def test_login_incorrect_password_rejected(self, async_client: AsyncClient) -> None:
        reg_payload = {
            "name": "Bob Jones",
            "email": "bob@meetmind.ai",
            "password": "CorrectPassword1!",
            "confirm_password": "CorrectPassword1!",
        }
        await async_client.post("/api/v1/auth/register", json=reg_payload)

        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "bob@meetmind.ai", "password": "WrongPassword1!"},
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"

    @pytest.mark.asyncio
    async def test_login_nonexistent_email_rejected(self, async_client: AsyncClient) -> None:
        response = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "ghost@meetmind.ai", "password": "AnyPassword1!"},
        )
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password"


class TestJWTSecurity:
    """Tests for JWT access token validation, claims, and expiration."""

    @pytest.mark.asyncio
    async def test_access_token_claims(self, async_client: AsyncClient) -> None:
        reg_payload = {
            "name": "Token Claims User",
            "email": "claims@meetmind.ai",
            "password": "TokenPassword1!",
            "confirm_password": "TokenPassword1!",
        }
        res = await async_client.post("/api/v1/auth/register", json=reg_payload)
        token = res.json()["access_token"]

        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        assert payload["email"] == "claims@meetmind.ai"
        assert payload["type"] == "access"
        assert "exp" in payload
        assert "sub" in payload

    @pytest.mark.asyncio
    async def test_expired_token_rejected(self, async_client: AsyncClient) -> None:
        # Create an already expired token
        past = datetime.now(timezone.utc) - timedelta(minutes=5)
        expired_payload = {
            "sub": "00000000-0000-0000-0000-000000000001",
            "email": "expired@meetmind.ai",
            "type": "access",
            "exp": int(past.timestamp()),
            "iat": int((past - timedelta(minutes=15)).timestamp()),
        }
        expired_token = jwt.encode(expired_payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)

        response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert response.status_code == 401
        assert "expired" in response.json()["detail"]


class TestRefreshTokenRotationAndReuse:
    """Tests for refresh token rotation, revocation, and reuse prevention."""

    @pytest.mark.asyncio
    async def test_refresh_token_rotation_success(self, async_client: AsyncClient) -> None:
        reg_payload = {
            "name": "Rotation User",
            "email": "rotation@meetmind.ai",
            "password": "RotationPassword1!",
            "confirm_password": "RotationPassword1!",
        }
        reg_res = await async_client.post("/api/v1/auth/register", json=reg_payload)
        refresh_token_1 = reg_res.json()["refresh_token"]

        # Rotate refresh token
        rotate_res = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token_1},
        )
        assert rotate_res.status_code == 200
        rotate_data = rotate_res.json()

        assert "access_token" in rotate_data
        assert "refresh_token" in rotate_data
        refresh_token_2 = rotate_data["refresh_token"]
        assert refresh_token_1 != refresh_token_2

        # The new access token should work
        me_res = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {rotate_data['access_token']}"},
        )
        assert me_res.status_code == 200
        assert me_res.json()["email"] == "rotation@meetmind.ai"

    @pytest.mark.asyncio
    async def test_refresh_token_reuse_rejection(self, async_client: AsyncClient) -> None:
        """
        When an already-rotated (revoked) refresh token is reused,
        the system MUST detect reuse and reject the request (and revoke all tokens in the family).
        """
        reg_payload = {
            "name": "Reuse Victim",
            "email": "reuse@meetmind.ai",
            "password": "ReusePassword1!",
            "confirm_password": "ReusePassword1!",
        }
        reg_res = await async_client.post("/api/v1/auth/register", json=reg_payload)
        refresh_token_1 = reg_res.json()["refresh_token"]

        # First rotation (legitimate)
        rotate_res = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token_1},
        )
        assert rotate_res.status_code == 200
        refresh_token_2 = rotate_res.json()["refresh_token"]

        # Second attempt using refresh_token_1 (REUSE ATTEMPT!)
        reuse_res = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token_1},
        )
        assert reuse_res.status_code == 401
        assert "reuse detected" in reuse_res.json()["detail"].lower()

        # Since family was revoked, the previously issued refresh_token_2 should ALSO now be rejected!
        subsequent_res = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token_2},
        )
        assert subsequent_res.status_code == 401


class TestLogoutAndRevocation:
    """Tests for POST /api/v1/auth/logout."""

    @pytest.mark.asyncio
    async def test_logout_revokes_refresh_token(self, async_client: AsyncClient) -> None:
        reg_payload = {
            "name": "Logout User",
            "email": "logout@meetmind.ai",
            "password": "LogoutPassword1!",
            "confirm_password": "LogoutPassword1!",
        }
        reg_res = await async_client.post("/api/v1/auth/register", json=reg_payload)
        refresh_token = reg_res.json()["refresh_token"]

        # Logout
        logout_res = await async_client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": refresh_token},
        )
        assert logout_res.status_code == 200
        assert logout_res.json()["message"] == "Successfully logged out"

        # Attempting to refresh with the logged-out token must fail
        refresh_res = await async_client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": refresh_token},
        )
        assert refresh_res.status_code == 401


class TestPasswordReset:
    """Tests for one-time password reset requests and confirmation."""

    @pytest.mark.asyncio
    async def test_reset_changes_password_revokes_sessions_and_consumes_token(
        self, async_client: AsyncClient, db_session
    ) -> None:
        registration = await async_client.post(
            "/api/v1/auth/register",
            json={
                "name": "Reset User",
                "email": "reset@meetmind.ai",
                "password": "OriginalPassword1!",
                "confirm_password": "OriginalPassword1!",
            },
        )
        assert registration.status_code == 201
        refresh_token = registration.json()["refresh_token"]

        request = await async_client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "RESET@meetmind.ai"},
        )
        assert request.status_code == 200
        assert request.json()["message"].startswith("If an account matches")
        assert request.json()["reset_url"]
        token = parse_qs(urlparse(request.json()["reset_url"]).query)["token"][0]
        record = await db_session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
        )
        assert record is not None

        reset = await async_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={
                "token": token,
                "password": "NewSecurePassword2!",
                "confirm_password": "NewSecurePassword2!",
            },
        )
        assert reset.status_code == 200

        user = await db_session.scalar(select(User).where(User.email == "reset@meetmind.ai"))
        assert user is not None
        assert verify_password("NewSecurePassword2!", user.hashed_password)
        assert record.used_at is not None

        old_refresh = await async_client.post(
            "/api/v1/auth/refresh", json={"refresh_token": refresh_token}
        )
        assert old_refresh.status_code == 401

        old_password_login = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "reset@meetmind.ai", "password": "OriginalPassword1!"},
        )
        assert old_password_login.status_code == 401
        new_password_login = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "reset@meetmind.ai", "password": "NewSecurePassword2!"},
        )
        assert new_password_login.status_code == 200

        reused = await async_client.post(
            "/api/v1/auth/password-reset/confirm",
            json={
                "token": token,
                "password": "AnotherSecurePassword3!",
                "confirm_password": "AnotherSecurePassword3!",
            },
        )
        assert reused.status_code == 400

    @pytest.mark.asyncio
    async def test_unknown_email_gets_generic_reset_response(
        self, async_client: AsyncClient
    ) -> None:
        response = await async_client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "unknown@meetmind.ai"},
        )
        assert response.status_code == 200
        assert response.json()["reset_url"] is None
        assert response.json()["message"].startswith("If an account matches")


class TestProtectedRoutes:
    """Tests for GET /api/v1/auth/me access control."""

    @pytest.mark.asyncio
    async def test_unauthorized_without_token(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_unauthorized_with_malformed_token(self, async_client: AsyncClient) -> None:
        response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid.token.string"},
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_authorized_get_me(self, async_client: AsyncClient) -> None:
        reg_payload = {
            "name": "Profile Owner",
            "email": "owner@meetmind.ai",
            "password": "OwnerPassword1!",
            "confirm_password": "OwnerPassword1!",
        }
        res = await async_client.post("/api/v1/auth/register", json=reg_payload)
        token = res.json()["access_token"]

        response = await async_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == "owner@meetmind.ai"
        assert data["full_name"] == "Profile Owner"
        assert data["is_active"] is True
