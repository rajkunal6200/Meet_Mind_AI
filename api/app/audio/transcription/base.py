"""Provider independent abstractions for asynchronous transcription."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.transcription.events import TranscriptionEvent

TranscriptionEventCallback = Callable[[TranscriptionEvent], Awaitable[None]]


class TranscriptionProvider(ABC):
    """Async contract implemented by remote and test transcription providers."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stable provider identifier used in emitted events."""
        raise NotImplementedError

    @abstractmethod
    async def connect(self, metadata: AudioStreamMetadata) -> None:
        """Open a provider session for one meeting audio stream."""
        raise NotImplementedError

    @abstractmethod
    async def send_audio(self, chunk: AudioChunk) -> None:
        """Send one PCM16 audio chunk to the connected provider."""
        raise NotImplementedError

    @abstractmethod
    def receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        """Yield transcript events until the provider session ends."""
        raise NotImplementedError

    @abstractmethod
    async def close(self) -> None:
        """Flush outstanding provider work and close the session."""
        raise NotImplementedError
