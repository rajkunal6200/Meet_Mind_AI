"""
Meeting Provider Registry.
Central factory and discovery registry for all supported meeting platforms.
"""

from typing import Any

from app.integrations.base import MeetingPlatform, MeetingProvider
from app.integrations.exceptions import ProviderNotFoundError
from app.integrations.google_meet.provider import GoogleMeetProvider
from app.integrations.microsoft_teams.provider import MicrosoftTeamsProvider
from app.integrations.mock.provider import MockMeetingProvider
from app.integrations.zoom.provider import ZoomMeetingProvider
from app.integrations.youtube_live import YouTubeLiveProvider


class ProviderRegistry:
    """Registry maintaining active meeting provider adapters."""

    def __init__(self) -> None:
        self._providers: dict[str, MeetingProvider] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        """Register default meeting platform adapters."""
        self.register(MockMeetingProvider())
        self.register(ZoomMeetingProvider())
        self.register(GoogleMeetProvider())
        self.register(MicrosoftTeamsProvider())
        self.register(YouTubeLiveProvider())

    def register(self, provider: MeetingProvider) -> None:
        """Register a provider instance."""
        self._providers[provider.platform.value.lower()] = provider

    def get(self, platform: str | MeetingPlatform) -> MeetingProvider:
        """Retrieve a registered provider by key (case-insensitive)."""
        key = platform.value.lower() if isinstance(platform, MeetingPlatform) else str(platform).lower()
        provider = self._providers.get(key)
        if not provider:
            raise ProviderNotFoundError(
                f"Meeting provider '{platform}' is not supported.",
                provider=key,
                details={"available_providers": list(self._providers.keys())},
            )
        return provider

    def list_available(self) -> list[dict[str, Any]]:
        """List metadata for all registered providers."""
        items: list[dict[str, Any]] = []
        for key, provider in self._providers.items():
            items.append({
                "id": key,
                "name": provider.name,
                "platform": provider.platform.value,
                "is_mock": key == "mock",
            })
        return items


# Singleton instance
_registry = ProviderRegistry()


def get_provider_registry() -> ProviderRegistry:
    """Return the global ProviderRegistry instance."""
    return _registry
