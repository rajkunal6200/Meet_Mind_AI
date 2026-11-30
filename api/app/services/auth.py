"""
Authentication and session management domain service.
Handles registration, login, token rotation, reuse detection, and revocation.
"""

import asyncio
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import secrets
import smtplib
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    get_password_hash,
    hash_token,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetConfirmResponse,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

logger = get_logger(__name__)


class AuthService:
    """Service encapsulating authentication, password verification, and token rotation."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def register(
        self,
        request: RegisterRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthResponse:
        """Register a new user, ensuring unique email and hashing password with Argon2id."""
        # Check for existing email (case-insensitive normalized)
        stmt = select(User).where(User.email == request.email)
        result = await self.db.execute(stmt)
        if result.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists",
            )

        # Hash password using Argon2id
        hashed_password = get_password_hash(request.password)

        user = User(
            email=request.email,
            full_name=request.name.strip(),
            hashed_password=hashed_password,
            is_active=True,
            is_verified=False,
        )
        self.db.add(user)
        await self.db.flush()  # Populates user.id

        # Generate tokens
        access_token, refresh_token, expires_in = await self._issue_session(
            user=user,
            family_id=uuid.uuid4(),
            ip_address=ip_address,
            user_agent=user_agent,
        )

        await self.db.commit()
        await self.db.refresh(user)

        logger.info("User registered successfully", user_id=str(user.id), email=user.email)

        return AuthResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserResponse.model_validate(user),
        )

    async def login(
        self,
        request: LoginRequest,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> AuthResponse:
        """Authenticate user by email and password, issuing access and refresh tokens."""
        stmt = select(User).where(User.email == request.email)
        result = await self.db.execute(stmt)
        user = result.scalar_one_or_none()

        # Constant-time comparison to prevent timing attacks
        if user is None or not verify_password(request.password, user.hashed_password):
            logger.warning("Failed login attempt", email=request.email)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is disabled",
            )

        access_token, refresh_token, expires_in = await self._issue_session(
            user=user,
            family_id=uuid.uuid4(),
            ip_address=ip_address,
            user_agent=user_agent,
        )

        await self.db.commit()
        logger.info("User logged in successfully", user_id=str(user.id))

        return AuthResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserResponse.model_validate(user),
        )

    async def request_password_reset(
        self,
        request: PasswordResetRequest,
    ) -> PasswordResetRequestResponse:
        """Issue a short-lived reset link without revealing whether an email exists."""
        sender = settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME
        smtp_configured = bool(settings.SMTP_HOST and sender)
        if not smtp_configured and not settings.is_development:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Password recovery is not configured for email delivery.",
            )

        message = "If an account matches that email, password reset instructions will be sent."
        user = await self.db.scalar(select(User).where(User.email == request.email))
        if user is None or not user.is_active:
            return PasswordResetRequestResponse(message=message)

        now = datetime.now(timezone.utc)
        await self.db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )

        plain_token = secrets.token_urlsafe(32)
        reset_token = PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(plain_token),
            expires_at=now + timedelta(minutes=30),
        )
        self.db.add(reset_token)
        await self.db.commit()

        reset_url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={plain_token}"
        if smtp_configured:
            try:
                await asyncio.to_thread(_send_password_reset_email, user.email, reset_url)
            except Exception:
                reset_token.used_at = datetime.now(timezone.utc)
                await self.db.commit()
                logger.exception("Password reset email delivery failed", user_id=str(user.id))
        elif settings.is_development:
            return PasswordResetRequestResponse(message=message, reset_url=reset_url)

        return PasswordResetRequestResponse(message=message)

    async def confirm_password_reset(
        self,
        request: PasswordResetConfirmRequest,
    ) -> PasswordResetConfirmResponse:
        """Consume a valid reset token, change the password, and revoke sessions."""
        now = datetime.now(timezone.utc)
        token = await self.db.scalar(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == hash_token(request.token))
            .with_for_update()
        )
        if token is None or token.used_at is not None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This password reset link is invalid or expired.",
            )

        expires_at = token.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            token.used_at = now
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This password reset link is invalid or expired.",
            )

        user = await self.db.get(User, token.user_id)
        if user is None or not user.is_active:
            token.used_at = now
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This password reset link is invalid or expired.",
            )

        user.hashed_password = get_password_hash(request.password)
        token.used_at = now
        await self.db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.id != token.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id)
            .values(is_revoked=True)
        )
        await self.db.commit()
        logger.info("Password reset completed", user_id=str(user.id))
        return PasswordResetConfirmResponse(
            message="Password reset successfully. Sign in with your new password."
        )

    async def rotate_refresh_token(
        self,
        plaintext_token: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> TokenResponse:
        """
        Rotate a refresh token.
        Enforces reuse detection: if a revoked token is used, all tokens in the family are revoked.
        """
        token_digest = hash_token(plaintext_token)

        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_digest)
        result = await self.db.execute(stmt)
        token_record = result.scalar_one_or_none()

        if token_record is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # ── Reuse Detection ──────────────────────────────────────────────────
        if token_record.is_revoked:
            logger.warning(
                "Refresh token reuse detected — revoking family",
                family_id=str(token_record.family_id),
                user_id=str(token_record.user_id),
            )
            # Revoke all tokens in the entire family immediately
            revoke_stmt = (
                update(RefreshToken)
                .where(RefreshToken.family_id == token_record.family_id)
                .values(is_revoked=True)
            )
            await self.db.execute(revoke_stmt)
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token reuse detected. All sessions in this chain have been revoked.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Check expiration
        now = datetime.now(timezone.utc)
        expires_at = token_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            token_record.is_revoked = True
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token has expired",
                headers={"WWW-Authenticate": "Bearer"},
            )

        # Fetch associated user
        user_stmt = select(User).where(User.id == token_record.user_id)
        user_result = await self.db.execute(user_stmt)
        user = user_result.scalar_one_or_none()

        if user is None or not user.is_active:
            token_record.is_revoked = True
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account no longer active",
            )

        # Invalidate the current refresh token
        token_record.is_revoked = True

        # Issue new token pair within the same token family
        access_token, new_refresh_token, expires_in = await self._issue_session(
            user=user,
            family_id=token_record.family_id,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        await self.db.commit()
        logger.info("Rotated refresh token", user_id=str(user.id), family_id=str(token_record.family_id))

        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
            expires_in=expires_in,
        )

    async def revoke_refresh_token(self, plaintext_token: str) -> None:
        """Revoke a refresh token on user logout."""
        token_digest = hash_token(plaintext_token)
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_digest)
        result = await self.db.execute(stmt)
        token_record = result.scalar_one_or_none()

        if token_record and not token_record.is_revoked:
            token_record.is_revoked = True
            await self.db.commit()
            logger.info("Revoked refresh token", user_id=str(token_record.user_id))

    async def _issue_session(
        self,
        user: User,
        family_id: uuid.UUID,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[str, str, int]:
        """Helper to create an access token and an encrypted/hashed refresh token session."""
        access_token = create_access_token(
            subject=str(user.id),
            email=user.email,
        )
        refresh_token = generate_refresh_token()
        refresh_hash = hash_token(refresh_token)

        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)

        session = RefreshToken(
            user_id=user.id,
            token_hash=refresh_hash,
            family_id=family_id,
            is_revoked=False,
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.db.add(session)

        expires_in = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        return access_token, refresh_token, expires_in


def _send_password_reset_email(recipient: str, reset_url: str) -> None:
    """Send a reset link using configured SMTP without blocking the event loop."""
    sender = settings.SMTP_FROM_EMAIL or settings.SMTP_USERNAME
    message = EmailMessage()
    message["Subject"] = "Reset your MeetMind password"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        "We received a request to reset your MeetMind password.\n\n"
        f"Use this one-time link within 30 minutes: {reset_url}\n\n"
        "If you did not request this, you can ignore this email."
    )

    with smtplib.SMTP(
        settings.SMTP_HOST,
        settings.SMTP_PORT,
        timeout=settings.SMTP_TIMEOUT_SECONDS,
    ) as server:
        if settings.SMTP_STARTTLS:
            server.starttls()
        if settings.SMTP_USERNAME:
            server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        server.send_message(message)
