"""Provider independent structured transcription events."""

from datetime import datetime, timezone
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.audio.base import TranscriptionEventType


class TranscriptionEvent(BaseModel):
    """A transcript segment with meeting scoped timing and provider metadata.

    ``start_timestamp`` and ``end_timestamp`` are offsets in seconds from the
    beginning of the audio stream. Compatibility properties expose the field names
    used by the earlier audio WebSocket payloads.
    """

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    meeting_id: str
    stream_id: str
    transcript_text: str = Field(
        validation_alias=AliasChoices("transcript_text", "transcript")
    )
    is_final: bool
    speaker_id: str | int | None = None
    start_timestamp: float = Field(default=0.0, ge=0.0)
    end_timestamp: float = Field(default=0.0, ge=0.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    provider: str
    event_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    words: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def transcript(self) -> str:
        """Legacy audio manager and WebSocket transcript property."""
        return self.transcript_text

    @property
    def event_type(self) -> TranscriptionEventType:
        """Legacy event category derived from the finality flag."""
        return TranscriptionEventType.FINAL if self.is_final else TranscriptionEventType.PARTIAL

    @property
    def speaker(self) -> str | None:
        """Legacy string speaker label."""
        return None if self.speaker_id is None else str(self.speaker_id)

    @property
    def start_ms(self) -> float:
        return self.start_timestamp * 1000.0

    @property
    def duration_ms(self) -> float:
        return max(0.0, self.end_timestamp - self.start_timestamp) * 1000.0

    @property
    def timestamp(self) -> float:
        """Legacy Unix timestamp in seconds."""
        return self.event_timestamp.timestamp()
