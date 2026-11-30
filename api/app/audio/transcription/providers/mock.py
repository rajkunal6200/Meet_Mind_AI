"""Deterministic, credential-free transcription provider for tests and local use."""

import asyncio
from collections.abc import AsyncIterator

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.exceptions import TranscriptionServiceError
from app.audio.providers.mock_audio import MOCK_TRANSCRIPT_SCRIPTS
from app.audio.transcription.base import TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent

_CLOSE_SENTINEL = object()


class MockTranscriptionProvider(TranscriptionProvider):
    """Emits deterministic sample events and supports direct event injection."""

    def __init__(self, script_lines: list[str] | None = None) -> None:
        self.script_lines = list(MOCK_TRANSCRIPT_SCRIPTS if script_lines is None else script_lines)
        self._metadata: AudioStreamMetadata | None = None
        self._events: asyncio.Queue[TranscriptionEvent | object] = asyncio.Queue()
        self._connected = False
        self._chunk_count = 0
        self._script_index = 0
        self._audio_elapsed = 0.0

    @property
    def name(self) -> str:
        return "mock"

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def received_audio_chunks(self) -> int:
        return self._chunk_count

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        if self._connected:
            if self._metadata and self._metadata.stream_id == metadata.stream_id:
                return
            raise TranscriptionServiceError("Mock provider is already connected to another stream.")
        self._metadata = metadata
        self._events = asyncio.Queue()
        self._connected = True
        self._chunk_count = 0
        self._script_index = 0
        self._audio_elapsed = 0.0

    async def send_audio(self, chunk: AudioChunk) -> None:
        if not self._connected or self._metadata is None:
            raise TranscriptionServiceError("Mock transcription provider is not connected.")
        if chunk.stream_id != self._metadata.stream_id:
            raise TranscriptionServiceError(
                "Audio chunk does not belong to this mock transcription stream.",
                stream_id=chunk.stream_id,
            )

        self._chunk_count += 1
        self._audio_elapsed += chunk.duration_ms / 1000.0
        if not self.script_lines or self._chunk_count % 5 != 0:
            return

        script = self.script_lines[self._script_index % len(self.script_lines)]
        words = script.split()
        phase = (self._chunk_count // 5) % 4
        if phase in (1, 2):
            word_count = max(1, int(len(words) * (phase / 3.0)))
            await self.inject_transcript(
                " ".join(words[:word_count]),
                is_final=False,
                start_timestamp=max(0.0, self._audio_elapsed - 0.5),
                end_timestamp=self._audio_elapsed,
                confidence=0.88,
                speaker_id="mock-speaker-0",
            )
        elif phase == 3:
            await self.inject_transcript(
                script,
                is_final=True,
                start_timestamp=max(0.0, self._audio_elapsed - 1.5),
                end_timestamp=self._audio_elapsed,
                confidence=0.96,
                speaker_id="mock-speaker-0",
            )
            self._script_index += 1

    async def inject_transcript(
        self,
        transcript_text: str,
        *,
        is_final: bool,
        start_timestamp: float = 0.0,
        end_timestamp: float = 0.0,
        confidence: float = 1.0,
        speaker_id: str | int | None = None,
    ) -> None:
        """Queue a test supplied transcript event for the connected stream."""
        if not self._connected or self._metadata is None:
            raise TranscriptionServiceError("Mock transcription provider is not connected.")
        text = transcript_text.strip()
        if not text:
            return
        event = TranscriptionEvent(
            meeting_id=self._metadata.meeting_id,
            stream_id=self._metadata.stream_id,
            transcript_text=text,
            is_final=is_final,
            speaker_id=speaker_id,
            start_timestamp=start_timestamp,
            end_timestamp=end_timestamp,
            confidence=confidence,
            provider=self.name,
        )
        await self._events.put(event)

    def receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        return self._receive_transcription_events()

    async def _receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        while True:
            event = await self._events.get()
            if event is _CLOSE_SENTINEL:
                return
            if isinstance(event, TranscriptionEvent):
                yield event

    async def close(self) -> None:
        if not self._connected:
            return
        self._connected = False
        await self._events.put(_CLOSE_SENTINEL)
