"""
Meeting platform integration endpoints:
- POST   /api/v1/integrations/{provider}/connect
- GET    /api/v1/integrations/{provider}/callback
- GET    /api/v1/integrations
- DELETE /api/v1/integrations/{provider}/disconnect
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.integration import (
    ConnectResponse,
    DisconnectResponse,
    IntegrationResponse,
    ProviderCatalogItem,
)
from app.services.integration import IntegrationService

router = APIRouter(prefix="/integrations", tags=["Integrations"])


@router.post(
    "/{provider}/connect",
    response_model=ConnectResponse,
    status_code=status.HTTP_200_OK,
    summary="Initiate OAuth connection flow for a meeting platform",
)
async def connect_provider(
    provider: str,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    redirect_uri: str | None = Query(default=None, description="Custom OAuth redirect URI"),
) -> ConnectResponse:
    """
    Generate an OAuth authorization URL with a cryptographically secure CSRF state token.
    For Mock provider, produces an instantaneous simulated callback URL.
    """
    effective_redirect_uri = (
        redirect_uri
        or f"{settings.FRONTEND_URL}/integrations/callback/{provider.lower()}"
    )
    service = IntegrationService(db)
    return await service.initiate_connect(
        user_id=current_user.id,
        provider_name=provider.lower(),
        redirect_uri=effective_redirect_uri,
    )


@router.get(
    "/{provider}/callback",
    response_model=IntegrationResponse,
    summary="OAuth callback handler for meeting platforms",
)
async def oauth_callback(
    provider: str,
    code: str = Query(..., description="OAuth authorization code"),
    state: str = Query(..., description="CSRF state token"),
    db: Annotated[AsyncSession, Depends(get_db)] = None,
    redirect: bool = Query(default=False, description="Redirect to frontend upon success"),
    redirect_uri: str | None = Query(default=None, description="Matching redirect URI"),
):
    """
    Validates state token against Redis/cache, exchanges code for access & refresh tokens,
    encrypts credentials at rest with AES-256 (Fernet), and activates the integration.
    """
    service = IntegrationService(db)
    integration = await service.handle_callback(
        provider_name=provider.lower(),
        code=code,
        state=state,
        redirect_uri=redirect_uri,
    )
    if redirect:
        return RedirectResponse(
            url=f"{settings.FRONTEND_URL}/integrations?status=connected&provider={provider.lower()}",
            status_code=status.HTTP_302_FOUND,
        )
    return IntegrationResponse.model_validate(integration)


@router.get(
    "",
    response_model=list[ProviderCatalogItem],
    summary="List supported platforms and user connection statuses",
)
async def list_integrations(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[ProviderCatalogItem]:
    """
    List all supported meeting integrations (Mock, Zoom, Google Meet, Microsoft Teams)
    and indicates whether the currently authenticated user has an active connection.
    """
    service = IntegrationService(db)
    return await service.list_user_integrations(user_id=current_user.id)


@router.delete(
    "/{provider}/disconnect",
    response_model=DisconnectResponse,
    summary="Disconnect and revoke integration credentials",
)
async def disconnect_provider(
    provider: str,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DisconnectResponse:
    """
    Revokes and permanently removes stored OAuth tokens for the given platform.
    """
    service = IntegrationService(db)
    await service.disconnect(user_id=current_user.id, provider_name=provider.lower())
    return DisconnectResponse(
        message=f"Successfully disconnected {provider.lower()} integration.",
        provider=provider.lower(),
    )
