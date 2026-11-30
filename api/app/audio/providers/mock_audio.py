"""
Functional Mock Audio Provider & Mock Transcription Provider for local development
and testing without third-party API credentials.
"""

import array
import asyncio
from collections.abc import AsyncGenerator, Callable
import math
import time
from typing import Any

from app.audio.base import (
    AudioChunk,
    AudioSink,
    AudioProvider,
    AudioStreamMetadata,
    TranscriptionCallback,
    TranscriptionEvent,
    TranscriptionEventType,
    TranscriptionProvider,
)
from app.audio.formats import AudioFormatSpec, STANDARD_AUDIO_SPEC
from app.core.logging import get_logger

logger = get_logger(__name__)

# Sample simulated utterances for testing realistic meeting dialogue
MOCK_TRANSCRIPT_SCRIPTS = [
    "Good morning everyone, let's start the architectural review.",
    "I've pushed the initial audio streaming pipeline with bounded queue buffers.",
    "The Deepgram WebSocket adapter handles both interim and final speech events.",
    "We should verify that out-of-order packets are reordered properly by the jitter buffer.",
    "We decided to keep the database migration in staging until the replay test passes.",
    "I will run the replay test by Friday and post the results.",
    "All tests are passing with zero external API dependencies.",
]


class MockAudioSource(AudioProvider):
    """
    Generates realistic synthetic 16kHz, mono, 16-bit linear PCM audio chunks
    with configurable intervals, sequence numbers, and timestamps.
    """

    def __init__(
        self,
        stream_id: str,
        chunk_duration_ms: int = 100,
        spec: AudioFormatSpec = STANDARD_AUDIO_SPEC,
        frequency_hz: float = 440.0,
    ):
        if chunk_duration_ms <= 0:
            raise ValueError("chunk_duration_ms must be positive")
        if spec.bit_depth != 16:
            raise ValueError("MockAudioSource only generates PCM16 audio")

        self.stream_id = stream_id
        self.chunk_duration_ms = chunk_duration_ms
        self.spec = spec
        self.frequency_hz = frequency_hz

        self._running = False
        self._has_started = False
        self._sequence = 0
        self._samples_per_chunk = int((chunk_duration_ms / 1000.0) * spec.sample_rate)
        self._generator_task: asyncio.Task | None = None
        self._phase = 0.0

    @property
    def sequence_number(self) -> int:
        return self._sequence

    @property
    def is_running(self) -> bool:
        return self._running

    def generate_chunk(self, is_speech: bool = True) -> AudioChunk:
        """Synthesize a single PCM16 audio chunk with harmonic speech-like modulation."""
        samples = array.array("h")
        sample_rate = self.spec.sample_rate
        freq = self.frequency_hz
        phase = self._phase

        # Synthesize harmonic wave (fundamental + 2nd harmonic + 3rd harmonic)
        for i in range(self._samples_per_chunk):
            t = (phase + i) / sample_rate
            if is_speech:
                # Combined harmonics mimicking vocal cord excitation
                val = (
                    0.6 * math.sin(2 * math.pi * freq * t)
                    + 0.3 * math.sin(2 * math.pi * (freq * 1.5) * t)
                    + 0.1 * math.sin(2 * math.pi * (freq * 2.0) * t)
                )
                scaled = int(val * 16000)  # Moderate amplitude
            else:
                scaled = 0  # Silence

            samples.append(max(-32768, min(32767, scaled)))

        self._phase = (phase + self._samples_per_chunk) % sample_rate
        now_ms = time.time() * 1000.0

        chunk = AudioChunk(
            stream_id=self.stream_id,
            sequence_number=self._sequence,
            timestamp_ms=now_ms,
            duration_ms=float(self.chunk_duration_ms),
            data=samples.tobytes(),
            format_spec=self.spec,
            is_speech=is_speech,
        )
        self._sequence += 1
        return chunk

    async def stream_chunks(
        self,
        duration_seconds: float | None = None,
        speech_duty_cycle: float = 0.8,
    ) -> AsyncGenerator[AudioChunk, None]:
        """
        Asynchronously yield synthetic audio chunks with natural speech/silence alternation.
        """
        if duration_seconds is not None and duration_seconds < 0:
            raise ValueError("duration_seconds cannot be negative")
        if not 0.0 <= speech_duty_cycle <= 1.0:
            raise ValueError("speech_duty_cycle must be between 0 and 1")
        # Retain the original convenience of allowing direct iteration without a
        # separate start() call, while respecting a prior explicit stop().
        if not self._has_started:
            self._running = True
            self._has_started = True
        interval = self.chunk_duration_ms / 1000.0
        start_time = time.monotonic()

        try:
            while self._running:
                if duration_seconds is not None and (time.monotonic() - start_time) >= duration_seconds:
                    break

                # Alternate between speech and pause cadence (e.g. 800ms speech, 200ms pause)
                elapsed = time.monotonic() - start_time
                is_speech = (elapsed % 2.0) < (2.0 * speech_duty_cycle)

                chunk = self.generate_chunk(is_speech=is_speech)
                yield chunk
                await asyncio.sleep(interval)
        finally:
            self._running = False

    async def start(self) -> None:
        self._running = True
        self._has_started = True

    async def stop(self) -> None:
        self._running = False
        self._has_started = True
        if self._generator_task and not self._generator_task.done():
            self._generator_task.cancel()


class MockAudioProvider(MockAudioSource):
    """Named provider entry point for synthetic PCM audio generation."""


class MockTranscriptionProvider(TranscriptionProvider, AudioSink):
    """
    Simulated speech-to-text provider that consumes audio chunks and emits realistic
    interim and final meeting transcript events without external network dependencies.
    """

    def __init__(self, script_lines: list[str] | None = None):
        self.script_lines = script_lines or MOCK_TRANSCRIPT_SCRIPTS
        self._callbacks: list[TranscriptionCallback] = []
        self._metadata: AudioStreamMetadata | None = None
        self._chunk_counter = 0
        self._script_index = 0
        self._is_connected = False

    @property
    def name(self) -> str:
        return "Mock STT Engine"

    def register_callback(self, callback: TranscriptionCallback) -> None:
        self._callbacks.append(callback)

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        self._metadata = metadata
        self._is_connected = True
        self._chunk_counter = 0
        self._script_index = 0
        logger.info("Connected to Mock Transcription Engine", stream_id=metadata.stream_id)

    async def send_audio(self, chunk: AudioChunk) -> None:
        if not self._is_connected:
            return

        self._chunk_counter += 1

        # Every 5 chunks (~500ms), emit a partial or final transcript
        if self._chunk_counter % 5 == 0:
            target_line = self.script_lines[self._script_index % len(self.script_lines)]
            words = target_line.split()

            # Cycle progress: partial words -> final full sentence
            step = (self._chunk_counter // 5) % 4
            if step in (1, 2):
                # Emit partial interim transcription
                partial_count = max(1, int(len(words) * (step / 3.0)))
                partial_text = " ".join(words[:partial_count])

                event = TranscriptionEvent(
                    stream_id=chunk.stream_id,
                    event_type=TranscriptionEventType.PARTIAL,
                    transcript=partial_text,
                    confidence=0.88,
                    is_final=False,
                    start_ms=chunk.timestamp_ms - 500,
                    duration_ms=500,
                    speaker="Alex Chen",
                )
                await self._broadcast(event)
            elif step == 3:
                # Emit final completed sentence
                event = TranscriptionEvent(
                    stream_id=chunk.stream_id,
                    event_type=TranscriptionEventType.FINAL,
                    transcript=target_line,
                    confidence=0.96,
                    is_final=True,
                    start_ms=chunk.timestamp_ms - 1500,
                    duration_ms=1500,
                    speaker="Alex Chen",
                )
                await self._broadcast(event)
                self._script_index += 1

    async def write_chunk(self, chunk: AudioChunk) -> None:
        await self.send_audio(chunk)

    async def _broadcast(self, event: TranscriptionEvent) -> None:
        for cb in self._callbacks:
            try:
                await cb(event)
            except Exception as e:
                logger.error("Error in mock transcription callback", error=str(e))

    async def close(self) -> None:
        self._is_connected = False
        logger.info("Mock transcription engine closed")
