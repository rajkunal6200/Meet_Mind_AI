"""Validated envelopes sent through the meeting WebSocket channels."""

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

WebSocketEventType = Literal[
    "connection.established",
    "connection.error",
    "transcription.interim",
    "transcription.final",
    "audio.stream.started",
    "audio.stream.stopped",
    "audio.stream.error",
    "meeting.started",
    "meeting.ended",
    "participant.joined",
    "participant.left",
    "provider.status",
]


class WebSocketEvent(BaseModel):
    """A bounded, JSON serializable event scoped to one meeting."""

    model_config = ConfigDict(extra="forbid")

    type: WebSocketEventType
    meeting_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    payload: dict[str, Any] = Field(default_factory=dict)

    def to_json(self) -> str:
        """Serialize with Pydantic's JSON encoders for UUIDs and datetimes."""
        return self.model_dump_json()
