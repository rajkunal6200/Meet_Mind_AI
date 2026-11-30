"""
Meeting platform integration exceptions.
"""

class IntegrationError(Exception):
    """Base exception for all meeting integration errors."""
    def __init__(self, message: str, provider: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.provider = provider
        self.details = details or {}


class ProviderNotFoundError(IntegrationError):
    """Raised when an unknown or unregistered meeting provider is requested."""
    pass


class OAuthError(IntegrationError):
    """Raised when an OAuth authorization or token exchange fails."""
    pass


class InvalidOAuthStateError(OAuthError):
    """Raised when an OAuth state parameter is missing, expired, or invalid (CSRF protection)."""
    pass


class MeetingNotFoundError(IntegrationError):
    """Raised when an external or local meeting does not exist on the provider."""
    pass


class MeetingConnectionError(IntegrationError):
    """Raised when MeetMind AI fails to connect to or capture media from a meeting."""
    pass


class WebhookVerificationError(IntegrationError):
    """Raised when a third-party webhook signature or challenge check fails."""
    pass


class TokenExpiredError(OAuthError):
    """Raised when an OAuth access token has expired and cannot be refreshed."""
    pass


class UnsupportedOperationError(IntegrationError):
    """Raised when an operation is not supported by the specified provider."""
    pass
