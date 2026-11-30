"""
Pydantic schemas for third-party meeting platform integrations.
"""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ConnectResponse(BaseModel):
    """Response containing authorization URL to redirect user to OAuth consent."""
    authorization_url: str
    state: str
    provider: str


class IntegrationResponse(BaseModel):
    """Safe view of a connected meeting platform (credentials stripped)."""
    id: uuid.UUID
    provider: str
    provider_account_id: str | None
    provider_account_email: str | None
    scopes: str | None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DisconnectResponse(BaseModel):
    message: str
    provider: str


class ProviderCatalogItem(BaseModel):
    id: str
    name: str
    platform: str
    is_mock: bool
    is_connected: bool = False
    connected_account_email: str | None = None
