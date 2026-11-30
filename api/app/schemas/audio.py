"""
Pydantic schemas for audio streaming, status inspection, and transcription events.
"""

from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class StartAudioStreamRequest(BaseModel):
    """Payload to initiate an audio stream session."""
    provider: Literal["local", "mock", "deepgram"] = Field(
        default="local",
        description="STT provider preference: local WhisperLive, mock, or legacy Deepgram",
    )
    sample_rate: int | None = Field(default=None, description="Audio sample rate in Hz")
    channels: int | None = Field(default=None, description="Audio channel count")
    language: str | None = Field(default=None, max_length=35, description="Language tag or auto-detection")


class AudioMetricsSchema(BaseModel):
    """Real-time observability metrics for buffer health."""
    buffered_chunks: int = 0
    buffered_bytes: int = 0
    buffered_duration_seconds: float = 0.0
    dropped_chunks: int = 0
    out_of_order_count: int = 0
    duplicate_chunks_count: int = 0
    total_chunks_processed: int = 0


class AudioStreamResponse(BaseModel):
    """Status details for an active or concluded audio stream."""
    stream_id: str
    meeting_id: str
    status: str
    sample_rate: int = 16000
    channels: int = 1
    total_chunks: int = 0
    total_bytes: int = 0
    duration_seconds: float = 0.0
    metrics: AudioMetricsSchema = Field(default_factory=AudioMetricsSchema)


class AudioStatusResponse(BaseModel):
    """Comprehensive status response for meeting audio ingestion."""
    meeting_id: str
    is_streaming: bool
    stream_id: str | None = None
    status: str = "inactive"
    metrics: AudioMetricsSchema = Field(default_factory=AudioMetricsSchema)
    provider: str | None = None


class TranscriptionEventSchema(BaseModel):
    """Live transcription event emitted over WebSocket."""
    stream_id: str
    event_type: str
    transcript: str
    confidence: float = 1.0
    is_final: bool = False
    start_ms: float = 0.0
    duration_ms: float = 0.0
    speaker: str | None = None
    words: list[dict[str, Any]] = Field(default_factory=list)
