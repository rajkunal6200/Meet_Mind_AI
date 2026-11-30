"""
Base abstractions, interfaces, and dataclasses for real-time audio streaming and transcription.
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from app.audio.formats import AudioFormatSpec, STANDARD_AUDIO_SPEC


class StreamStatus(str, Enum):
    """Lifecycle states of an active audio stream."""
    INITIALIZING = "initializing"
    STREAMING = "streaming"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


class TranscriptionEventType(str, Enum):
    """Categorization of speech-to-text transcript events."""
    PARTIAL = "partial"
    FINAL = "final"
    SPEECH_STARTED = "speech_started"
    UTTERANCE_END = "utterance_end"
    ERROR = "error"


@dataclass
class AudioChunk:
    """An atomic segment of streamed audio."""
    stream_id: str
    sequence_number: int
    timestamp_ms: float
    duration_ms: float
    data: bytes
    format_spec: AudioFormatSpec = STANDARD_AUDIO_SPEC
    is_speech: bool = True

    @property
    def byte_length(self) -> int:
        return len(self.data)


@dataclass
class AudioStreamMetadata:
    """Metadata detailing the state and metrics of an audio stream."""
    stream_id: str
    meeting_id: str
    user_id: str
    format_spec: AudioFormatSpec = STANDARD_AUDIO_SPEC
    created_at: float = field(default_factory=lambda: datetime.now(timezone.utc).timestamp())
    total_chunks: int = 0
    total_bytes: int = 0
    duration_seconds: float = 0.0
    status: StreamStatus = StreamStatus.INITIALIZING


@dataclass
class BufferMetrics:
    """Real-time observability metrics for the audio queue."""
    buffered_chunks: int = 0
    buffered_bytes: int = 0
    buffered_duration_seconds: float = 0.0
    dropped_chunks: int = 0
    out_of_order_count: int = 0
    duplicate_chunks_count: int = 0
    total_chunks_processed: int = 0


@dataclass
class TranscriptionEvent:
    """Real-time speech-to-text event emitted by transcription providers."""
    stream_id: str
    event_type: TranscriptionEventType
    transcript: str
    confidence: float = 1.0
    is_final: bool = False
    start_ms: float = 0.0
    duration_ms: float = 0.0
    speaker: str | None = None
    words: list[dict[str, Any]] = field(default_factory=list)
    raw_payload: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=lambda: datetime.now(timezone.utc).timestamp())


class AudioSink(ABC):
    """Consumer interface for processed audio chunks (e.g. STT, storage, WebSocket)."""

    @abstractmethod
    async def write_chunk(self, chunk: AudioChunk) -> None:
        """Receive and process a single audio chunk."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Flush buffers and gracefully close the sink."""
        pass


class AudioSource(ABC):
    """Producer interface for incoming audio chunks."""

    @abstractmethod
    async def start(self) -> None:
        """Start the audio stream generation."""
        pass

    @abstractmethod
    async def stop(self) -> None:
        """Stop audio stream generation."""
        pass


class AudioProvider(AudioSource):
    """Interface for providers that asynchronously produce audio chunks."""

    @abstractmethod
    def stream_chunks(self) -> AsyncIterator[AudioChunk]:
        """Yield chunks until the provider is stopped or its input ends."""
        raise NotImplementedError


class AudioProcessor(ABC):
    """Transformation interface for audio chunks (e.g. resampling, normalization)."""

    @abstractmethod
    def process(self, chunk: AudioChunk) -> AudioChunk:
        """Transform chunk and return modified result."""
        pass


TranscriptionCallback = Callable[[TranscriptionEvent], Awaitable[None]]


class TranscriptionProvider(ABC):
    """Abstract interface for speech-to-text engines (Deepgram, Whisper, Mock)."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Display name of the transcription provider."""
        pass

    @abstractmethod
    async def connect(self, metadata: AudioStreamMetadata) -> None:
        """Establish connection to transcription backend."""
        pass

    @abstractmethod
    async def send_audio(self, chunk: AudioChunk) -> None:
        """Stream an audio chunk to the transcription service."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close connection and flush pending transcripts."""
        pass

    @abstractmethod
    def register_callback(self, callback: TranscriptionCallback) -> None:
        """Register listener for incoming transcription events."""
        pass
