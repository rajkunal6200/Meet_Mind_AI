"""
Authentication API endpoints:
- POST /api/v1/auth/register
- POST /api/v1/auth/login
- POST /api/v1/auth/refresh
- POST /api/v1/auth/logout
- GET  /api/v1/auth/me
- POST /api/v1/auth/password-reset/request
- POST /api/v1/auth/password-reset/confirm
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.rate_limit import get_client_ip, rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    PasswordResetConfirmRequest,
    PasswordResetConfirmResponse,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user",
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def register(
    request: Request,
    body: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """
    Register a new user with full name, email, and password.
    - Passwords are encrypted using Argon2id.
    - Unique email constraint enforced (returns 409 Conflict if email is taken).
    - Returns initial access and refresh tokens.
    """
    service = AuthService(db)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("User-Agent")
    return await service.register(body, ip_address=client_ip, user_agent=user_agent)


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Authenticate user and issue tokens",
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def login(
    request: Request,
    body: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    """
    Authenticate an existing user using email and password.
    - Returns a short-lived JWT access token and rotated refresh token.
    - Prevents user enumeration by returning generic 401 Unauthorized errors.
    """
    service = AuthService(db)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("User-Agent")
    return await service.login(body, ip_address=client_ip, user_agent=user_agent)


@router.post(
    "/password-reset/request",
    response_model=PasswordResetRequestResponse,
    summary="Request a password reset link",
    dependencies=[Depends(rate_limit(max_requests=5, window_seconds=60))],
)
async def request_password_reset(
    body: PasswordResetRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PasswordResetRequestResponse:
    """Send reset instructions, returning a local link only in development mode."""
    return await AuthService(db).request_password_reset(body)


@router.post(
    "/password-reset/confirm",
    response_model=PasswordResetConfirmResponse,
    summary="Set a new password using a reset token",
    dependencies=[Depends(rate_limit(max_requests=10, window_seconds=60))],
)
async def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PasswordResetConfirmResponse:
    """Consume a one-time reset token and revoke the user's existing sessions."""
    return await AuthService(db).confirm_password_reset(body)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate refresh token and issue new access token",
    dependencies=[Depends(rate_limit(max_requests=30, window_seconds=60))],
)
async def refresh_token(
    request: Request,
    body: RefreshTokenRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """
    Rotate a refresh token:
    - Verifies the cryptographic hash of the presented refresh token.
    - Issues a new access token and a brand-new rotated refresh token.
    - Detects token reuse: if a previously revoked/rotated token is presented,
      all active tokens in that family are immediately revoked for security.
    """
    service = AuthService(db)
    client_ip = get_client_ip(request)
    user_agent = request.headers.get("User-Agent")
    return await service.rotate_refresh_token(
        body.refresh_token,
        ip_address=client_ip,
        user_agent=user_agent,
    )


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Revoke refresh token and terminate session",
)
async def logout(
    body: LogoutRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    """
    Revoke the specified refresh token in the database so it can no longer be used.
    """
    service = AuthService(db)
    await service.revoke_refresh_token(body.refresh_token)
    return {"message": "Successfully logged out"}


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current authenticated user profile",
)
async def get_me(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> UserResponse:
    """
    Return the profile of the currently authenticated user identified by the Bearer access token.
    """
    return UserResponse.model_validate(current_user)
