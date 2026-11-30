"""
Abstract base architecture and shared data contracts for meeting integrations.
All provider implementations (Zoom, Google Meet, Teams, Mock) implement MeetingProvider.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class MeetingPlatform(str, Enum):
    ZOOM = "zoom"
    GOOGLE_MEET = "google_meet"
    MICROSOFT_TEAMS = "microsoft_teams"
    YOUTUBE_LIVE = "youtube_live"
    MOCK = "mock"
    DESKTOP = "desktop"


class MeetingSessionStatus(str, Enum):
    CONNECTING = "connecting"
    ACTIVE = "active"
    PAUSED = "paused"
    ENDED = "ended"
    FAILED = "failed"


class ParticipantRole(str, Enum):
    HOST = "host"
    COHOST = "cohost"
    ATTENDEE = "attendee"


class MeetingEventType(str, Enum):
    MEETING_STARTED = "meeting.started"
    MEETING_ENDED = "meeting.ended"
    PARTICIPANT_JOINED = "participant.joined"
    PARTICIPANT_LEFT = "participant.left"
    MEDIA_CONNECTED = "media.connected"
    MEDIA_DISCONNECTED = "media.disconnected"
    SPEAKER_ACTIVE = "speaker.active"


@dataclass
class OAuthAuthorizationDetails:
    """OAuth URL and state generated to initiate consent flow."""
    authorization_url: str
    state: str
    provider: str


@dataclass
class OAuthTokenResponse:
    """Tokens obtained following successful OAuth code exchange."""
    access_token: str
    refresh_token: str | None = None
    expires_in: int | None = None
    scope: str | None = None
    token_type: str = "Bearer"
    account_id: str | None = None
    account_email: str | None = None


@dataclass
class MeetingMetadata:
    """Unified meeting metadata across heterogeneous platforms."""
    external_meeting_id: str
    title: str
    join_url: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    host_email: str | None = None
    passcode: str | None = None
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConnectionStatus:
    """Current connection state of MeetMind AI relative to a meeting."""
    is_connected: bool
    status: MeetingSessionStatus
    session_id: str | None = None
    started_at: datetime | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class MeetingLifecycleEvent:
    """Represents a meeting start/end or connection state change."""
    event_type: MeetingEventType
    provider: str
    external_meeting_id: str
    timestamp: datetime
    session_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class MeetingParticipantEvent:
    """Represents an attendee joining, leaving, or speaking."""
    event_type: MeetingEventType
    provider: str
    external_meeting_id: str
    display_name: str
    external_user_id: str | None = None
    email: str | None = None
    role: ParticipantRole = ParticipantRole.ATTENDEE
    timestamp: datetime | None = None
    is_speaking: bool = False


class MeetingProvider(ABC):
    """
    Abstract interface that all meeting platform providers must implement.
    Guarantees consistent behaviour across Mock, Zoom, Google Meet, and Microsoft Teams.
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable provider name, e.g. 'Zoom'."""
        pass

    @property
    @abstractmethod
    def platform(self) -> MeetingPlatform:
        """MeetingPlatform enum value."""
        pass

    @abstractmethod
    async def get_authorization_url(self, state: str, redirect_uri: str) -> OAuthAuthorizationDetails:
        """Generate the third-party OAuth 2.0 authorization URL."""
        pass

    @abstractmethod
    async def handle_oauth_callback(self, code: str, redirect_uri: str) -> OAuthTokenResponse:
        """Exchange the authorization code for encrypted access and refresh tokens."""
        pass

    @abstractmethod
    async def fetch_meeting_metadata(
        self,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> MeetingMetadata:
        """Fetch real-time metadata (title, host, scheduled times) for an external meeting."""
        pass

    @abstractmethod
    async def connect_to_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
        options: dict[str, Any] | None = None,
    ) -> ConnectionStatus:
        """Initiate connection (or spawn bot/RTMS stream) to capture meeting audio."""
        pass

    @abstractmethod
    async def disconnect_from_meeting(
        self,
        meeting_id: str,
        external_meeting_id: str,
        access_token: str | None = None,
    ) -> ConnectionStatus:
        """Gracefully disconnect from the meeting session and terminate media capture."""
        pass

    @abstractmethod
    async def check_connection_status(
        self,
        meeting_id: str,
        external_meeting_id: str,
    ) -> ConnectionStatus:
        """Query live connection and streaming status for a meeting."""
        pass

    @abstractmethod
    async def verify_webhook(self, headers: dict[str, str], body_bytes: bytes) -> bool:
        """Cryptographically verify that an incoming webhook originated from this platform."""
        pass

    @abstractmethod
    async def parse_webhook_event(
        self,
        payload: dict[str, Any],
    ) -> MeetingLifecycleEvent | MeetingParticipantEvent | None:
        """Parse raw third-party webhook payload into normalized domain events."""
        pass
