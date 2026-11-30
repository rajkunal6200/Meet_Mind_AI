"""Meeting platform integrations package."""

from app.integrations.base import (
    ConnectionStatus,
    MeetingEventType,
    MeetingLifecycleEvent,
    MeetingMetadata,
    MeetingParticipantEvent,
    MeetingPlatform,
    MeetingProvider,
    MeetingSessionStatus,
    OAuthAuthorizationDetails,
    OAuthTokenResponse,
    ParticipantRole,
)
from app.integrations.exceptions import (
    IntegrationError,
    InvalidOAuthStateError,
    MeetingConnectionError,
    MeetingNotFoundError,
    OAuthError,
    ProviderNotFoundError,
    TokenExpiredError,
    UnsupportedOperationError,
    WebhookVerificationError,
)
from app.integrations.registry import ProviderRegistry, get_provider_registry

__all__ = [
    "ConnectionStatus",
    "MeetingEventType",
    "MeetingLifecycleEvent",
    "MeetingMetadata",
    "MeetingParticipantEvent",
    "MeetingPlatform",
    "MeetingProvider",
    "MeetingSessionStatus",
    "OAuthAuthorizationDetails",
    "OAuthTokenResponse",
    "ParticipantRole",
    "IntegrationError",
    "InvalidOAuthStateError",
    "MeetingConnectionError",
    "MeetingNotFoundError",
    "OAuthError",
    "ProviderNotFoundError",
    "TokenExpiredError",
    "UnsupportedOperationError",
    "WebhookVerificationError",
    "ProviderRegistry",
    "get_provider_registry",
]
