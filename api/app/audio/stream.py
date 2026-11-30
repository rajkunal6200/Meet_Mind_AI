"""
AudioStream implementation: manages chunk normalization, resampling, buffering,
sink dispatching, and stream lifecycle state.
"""

import asyncio
from datetime import datetime, timezone
import time
from typing import Any

from app.audio.base import (
    AudioChunk,
    AudioSink,
    AudioStreamMetadata,
    BufferMetrics,
    StreamStatus,
)
from app.audio.buffer import AudioBuffer, OverflowPolicy
from app.audio.exceptions import AudioStreamClosedError, MalformedAudioError
from app.audio.formats import (
    AudioFormat,
    AudioFormatSpec,
    STANDARD_AUDIO_SPEC,
    detect_audio_format,
    parse_wav_header,
)
from app.audio.processors.normalizer import AudioNormalizer
from app.audio.processors.resampler import AudioResampler
from app.audio.processors.validator import AudioValidator
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class AudioStream:
    """
    Coordinates end-to-end ingestion of audio frames for a single meeting session.
    - Decodes headers (e.g. WAV/RIFF)
    - Validates audio chunk properties
    - Normalizes audio (mono downmix, int16 clamping)
    - Resamples to standard 16,000 Hz PCM
    - Pushes to bounded real-time jitter buffer
    - Dispatches ready chunks asynchronously to registered AudioSinks (STT, storage, ws)
    """

    def __init__(
        self,
        stream_id: str,
        meeting_id: str,
        user_id: str,
        target_spec: AudioFormatSpec = STANDARD_AUDIO_SPEC,
        max_buffer_seconds: float = settings.AUDIO_BUFFER_MAX_SECONDS,
        overflow_policy: OverflowPolicy = OverflowPolicy.DROP_OLDEST,
    ):
        self.stream_id = stream_id
        self.meeting_id = meeting_id
        self.user_id = user_id
        self.target_spec = target_spec

        self.metadata = AudioStreamMetadata(
            stream_id=stream_id,
            meeting_id=meeting_id,
            user_id=user_id,
            format_spec=target_spec,
            status=StreamStatus.INITIALIZING,
        )

        # Processing pipeline components
        self.validator = AudioValidator()
        self.normalizer = AudioNormalizer()
        self.resampler = AudioResampler(target_sample_rate=target_spec.sample_rate)
        self.buffer = AudioBuffer(
            max_duration_seconds=max_buffer_seconds,
            overflow_policy=overflow_policy,
        )

        # Sinks (downstream consumers)
        self._sinks: set[AudioSink] = set()
        self._sink_lock = asyncio.Lock()

        # Background consumer task
        self._pump_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    @property
    def status(self) -> StreamStatus:
        return self.metadata.status

    def is_active(self) -> bool:
        return self.metadata.status in (StreamStatus.INITIALIZING, StreamStatus.STREAMING)

    async def start(self) -> None:
        """Start the stream and launch the background audio dispatch worker."""
        async with self._lock:
            if self.metadata.status == StreamStatus.STREAMING:
                return

            self.metadata.status = StreamStatus.STREAMING
            self._pump_task = asyncio.create_task(
                self._dispatch_loop(),
                name=f"audio_pump_{self.stream_id}",
            )
            logger.info("Audio stream started", stream_id=self.stream_id, meeting_id=self.meeting_id)

    async def ingest_chunk(
        self,
        raw_data: bytes,
        sequence_number: int,
        timestamp_ms: float | None = None,
        source_spec: AudioFormatSpec | None = None,
    ) -> AudioChunk | None:
        """
        Accept an incoming raw audio packet, normalize and resample it,
        and enqueue it into the bounded real-time audio buffer.
        """
        if self.metadata.status == StreamStatus.STOPPED:
            raise AudioStreamClosedError("Stream is stopped.", stream_id=self.stream_id)

        if not raw_data:
            return None

        # 1. Header detection & format resolution
        spec = source_spec or self.target_spec
        data = raw_data

        detected_format = detect_audio_format(data)
        if detected_format == AudioFormat.WAV:
            spec, data = parse_wav_header(data)
        elif detected_format in (AudioFormat.WEBM, AudioFormat.OPUS):
            # Pass through with detected format spec; downstream pipeline validates codec
            spec = AudioFormatSpec(
                sample_rate=spec.sample_rate,
                channels=spec.channels,
                bit_depth=spec.bit_depth,
                format=detected_format,
            )

        now_ms = timestamp_ms if timestamp_ms is not None else (time.time() * 1000.0)
        duration_ms = spec.calculate_duration_ms(len(data))

        initial_chunk = AudioChunk(
            stream_id=self.stream_id,
            sequence_number=sequence_number,
            timestamp_ms=now_ms,
            duration_ms=duration_ms,
            data=data,
            format_spec=spec,
        )

        # 2. Validation
        validated_chunk = self.validator.process(initial_chunk)

        # 3. Normalization (stereo to mono, gain, int16 range clamping)
        normalized_chunk = self.normalizer.process(validated_chunk)

        # 4. Resampling to target rate (16kHz)
        final_chunk = self.resampler.process(normalized_chunk)

        # 5. Push to buffer
        accepted = await self.buffer.push(final_chunk)
        if accepted:
            self.metadata.total_chunks += 1
            self.metadata.total_bytes += len(raw_data)
            self.metadata.duration_seconds += final_chunk.duration_ms / 1000.0
            return final_chunk

        return None

    async def add_sink(self, sink: AudioSink) -> None:
        """Register an audio consumer sink."""
        async with self._sink_lock:
            self._sinks.add(sink)

    async def remove_sink(self, sink: AudioSink) -> None:
        """Remove a registered audio consumer sink."""
        async with self._sink_lock:
            self._sinks.discard(sink)

    async def _dispatch_loop(self) -> None:
        """
        Background worker that continuously pulls ready chunks from the buffer
        and broadcasts them concurrently to all registered sinks.
        """
        try:
            while True:
                chunk = await self.buffer.pop(timeout=0.25)
                if chunk is None:
                    if self.buffer.is_closed:
                        break
                    continue

                if self.metadata.status == StreamStatus.PAUSED:
                    continue

                async with self._sink_lock:
                    sinks = list(self._sinks)

                if sinks:
                    # Dispatch to all sinks in parallel
                    await asyncio.gather(
                        *(sink.write_chunk(chunk) for sink in sinks),
                        return_exceptions=True,
                    )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error("Error in audio stream dispatch loop", stream_id=self.stream_id, error=str(e))
            self.metadata.status = StreamStatus.ERROR

    async def pause(self) -> None:
        """Pause audio dispatching."""
        self.metadata.status = StreamStatus.PAUSED
        logger.info("Audio stream paused", stream_id=self.stream_id)

    async def resume(self) -> None:
        """Resume audio dispatching."""
        self.metadata.status = StreamStatus.STREAMING
        logger.info("Audio stream resumed", stream_id=self.stream_id)

    async def stop(self) -> None:
        """Gracefully close the audio stream, drain buffers, and close sinks."""
        async with self._lock:
            if self.metadata.status == StreamStatus.STOPPED:
                return

            self.metadata.status = StreamStatus.STOPPED

            # Close buffer to drain remaining chunks
            await self.buffer.close()

            # Wait for dispatcher to finish draining
            if self._pump_task and not self._pump_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(self._pump_task), timeout=2.0)
                except asyncio.TimeoutError:
                    self._pump_task.cancel()
                    await asyncio.gather(self._pump_task, return_exceptions=True)

            # Close all registered sinks
            async with self._sink_lock:
                sinks = list(self._sinks)
                self._sinks.clear()

            await asyncio.gather(
                *(sink.close() for sink in sinks),
                return_exceptions=True,
            )

            logger.info(
                "Audio stream closed gracefully",
                stream_id=self.stream_id,
                total_chunks=self.metadata.total_chunks,
                total_bytes=self.metadata.total_bytes,
                duration_seconds=self.metadata.duration_seconds,
            )

    def get_metrics(self) -> BufferMetrics:
        """Fetch live buffer performance and health metrics."""
        return self.buffer.get_metrics()
