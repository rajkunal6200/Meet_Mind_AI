"""Bounded asynchronous buffer for audio chunks."""

import asyncio
from collections import deque
from enum import Enum
import math
import time

from app.audio.base import AudioChunk, BufferMetrics
from app.audio.exceptions import AudioBufferOverflowError, AudioStreamClosedError


class OverflowPolicy(str, Enum):
    """Action to take when adding a chunk would exceed the buffer capacity."""

    DROP_OLDEST = "drop_oldest"
    REJECT = "reject"
    BACKPRESSURE = "backpressure"


class AudioBuffer:
    """A duration and byte bounded queue with ordering and duplicate protection.

    Chunks are emitted in sequence order when possible. A small jitter window holds
    early arrivals until their missing predecessors arrive; closing the buffer flushes
    any remaining chunks so consumers can drain it.
    """

    # Upper bound for supported PCM16 input: 48 kHz, stereo, two bytes per sample.
    _MAX_SUPPORTED_BYTES_PER_SECOND = 48_000 * 2 * 2

    def __init__(
        self,
        max_duration_seconds: float = 30.0,
        overflow_policy: OverflowPolicy = OverflowPolicy.DROP_OLDEST,
        reorder_window_size: int = 8,
        max_buffer_bytes: int | None = None,
    ) -> None:
        if not math.isfinite(max_duration_seconds) or max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be a finite positive number")
        if reorder_window_size < 0:
            raise ValueError("reorder_window_size cannot be negative")

        self.max_duration_seconds = max_duration_seconds
        self.overflow_policy = OverflowPolicy(overflow_policy)
        self.reorder_window_size = reorder_window_size
        self.max_buffer_bytes = (
            max_buffer_bytes
            if max_buffer_bytes is not None
            else max(1, int(max_duration_seconds * self._MAX_SUPPORTED_BYTES_PER_SECOND))
        )
        if self.max_buffer_bytes <= 0:
            raise ValueError("max_buffer_bytes must be positive")

        self._queue: deque[AudioChunk] = deque()
        self._reorder_buffer: dict[int, AudioChunk] = {}
        self._lock = asyncio.Lock()
        self._has_item = asyncio.Event()
        self._has_space = asyncio.Event()
        self._has_space.set()
        self._closed = False

        self._seen_sequences: set[int] = set()
        self._seen_sequence_order: deque[int] = deque()
        self._dedupe_window_size = 2048
        self._expected_sequence = 0

        self._metrics = BufferMetrics()
        self._total_bytes = 0
        self._total_duration_ms = 0.0

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def current_duration_seconds(self) -> float:
        return self._total_duration_ms / 1000.0

    @property
    def size(self) -> int:
        return len(self._queue) + len(self._reorder_buffer)

    async def push(self, chunk: AudioChunk) -> bool:
        """Add a chunk, returning ``False`` for duplicates or dropped input.

        ``BACKPRESSURE`` waits for a consumer to free capacity. ``REJECT`` raises
        ``AudioBufferOverflowError``. ``DROP_OLDEST`` evicts buffered chunks until
        the new chunk fits, or drops the new chunk if it cannot fit by itself.
        """
        duration_ms = chunk.duration_ms
        if not math.isfinite(duration_ms) or duration_ms <= 0:
            raise ValueError("chunk duration_ms must be a finite positive number")
        if chunk.sequence_number < 0:
            raise ValueError("chunk sequence_number cannot be negative")

        while True:
            async with self._lock:
                if self._closed:
                    raise AudioStreamClosedError(
                        "Cannot push chunk to a closed audio buffer.",
                        stream_id=chunk.stream_id,
                    )

                sequence = chunk.sequence_number
                if sequence in self._seen_sequences or sequence < self._expected_sequence:
                    self._metrics.duplicate_chunks_count += 1
                    return False

                if self._chunk_exceeds_capacity(chunk):
                    if self.overflow_policy == OverflowPolicy.REJECT:
                        raise self._overflow_error(chunk)

                    if self.overflow_policy == OverflowPolicy.BACKPRESSURE:
                        if self._chunk_exceeds_empty_capacity(chunk):
                            raise self._overflow_error(chunk)
                        # A full jitter buffer can otherwise wait forever for a
                        # missing predecessor that is itself blocked by capacity.
                        if self._reorder_buffer:
                            self._release_oldest_reordered()
                            self._has_item.set()
                        # Clearing while holding the lock prevents a lost wakeup.
                        self._has_space.clear()
                        should_wait = True
                    else:
                        while self.size and self._chunk_exceeds_capacity(chunk):
                            self._drop_oldest()
                        if self._chunk_exceeds_capacity(chunk):
                            self._metrics.dropped_chunks += 1
                            self._update_metrics()
                            return False
                        should_wait = False
                else:
                    should_wait = False

                if not should_wait:
                    self._remember_sequence(sequence)
                    self._total_bytes += chunk.byte_length
                    self._total_duration_ms += chunk.duration_ms
                    self._enqueue_in_sequence_order(chunk)
                    self._update_metrics()
                    self._has_item.set()
                    return True

            await self._has_space.wait()

    def _chunk_exceeds_empty_capacity(self, chunk: AudioChunk) -> bool:
        return (
            chunk.duration_ms / 1000.0 > self.max_duration_seconds + 1e-9
            or chunk.byte_length > self.max_buffer_bytes
        )

    def _chunk_exceeds_capacity(self, chunk: AudioChunk) -> bool:
        return (
            self.current_duration_seconds + chunk.duration_ms / 1000.0
            > self.max_duration_seconds + 1e-9
            or self._total_bytes + chunk.byte_length > self.max_buffer_bytes
        )

    def _overflow_error(self, chunk: AudioChunk) -> AudioBufferOverflowError:
        return AudioBufferOverflowError(
            "Audio buffer capacity exceeded.",
            stream_id=chunk.stream_id,
            details={
                "buffered_duration_seconds": self.current_duration_seconds,
                "max_duration_seconds": self.max_duration_seconds,
                "buffered_bytes": self._total_bytes,
                "max_buffer_bytes": self.max_buffer_bytes,
            },
        )

    def _remember_sequence(self, sequence: int) -> None:
        self._seen_sequences.add(sequence)
        self._seen_sequence_order.append(sequence)
        while len(self._seen_sequence_order) > self._dedupe_window_size:
            expired = self._seen_sequence_order.popleft()
            self._seen_sequences.discard(expired)

    def _enqueue_in_sequence_order(self, chunk: AudioChunk) -> None:
        sequence = chunk.sequence_number
        if sequence == self._expected_sequence:
            self._enqueue(chunk)
            self._expected_sequence += 1
            while self._expected_sequence in self._reorder_buffer:
                next_chunk = self._reorder_buffer.pop(self._expected_sequence)
                self._enqueue(next_chunk)
                self._expected_sequence += 1
            return

        self._metrics.out_of_order_count += 1
        self._reorder_buffer[sequence] = chunk

        if len(self._reorder_buffer) > self.reorder_window_size:
            self._release_oldest_reordered()

    def _release_oldest_reordered(self) -> None:
        """Advance past the earliest pending sequence to release jitter-buffer pressure."""
        next_sequence = min(self._reorder_buffer)
        next_chunk = self._reorder_buffer.pop(next_sequence)
        self._enqueue(next_chunk)
        self._expected_sequence = next_sequence + 1
        while self._expected_sequence in self._reorder_buffer:
            next_chunk = self._reorder_buffer.pop(self._expected_sequence)
            self._enqueue(next_chunk)
            self._expected_sequence += 1

    def _enqueue(self, chunk: AudioChunk) -> None:
        self._queue.append(chunk)
        self._metrics.total_chunks_processed += 1

    def _drop_oldest(self) -> None:
        if self._queue:
            dropped = self._queue.popleft()
        else:
            sequence = min(self._reorder_buffer)
            dropped = self._reorder_buffer.pop(sequence)
        self._total_bytes -= dropped.byte_length
        self._total_duration_ms -= dropped.duration_ms
        self._metrics.dropped_chunks += 1
        self._update_metrics()
        self._has_space.set()

    async def pop(self, timeout: float | None = None) -> AudioChunk | None:
        """Return the next ready chunk, or ``None`` on timeout or after draining."""
        started_at = time.monotonic()
        while True:
            async with self._lock:
                if self._queue:
                    chunk = self._queue.popleft()
                    self._total_bytes -= chunk.byte_length
                    self._total_duration_ms -= chunk.duration_ms
                    self._update_metrics()
                    self._has_space.set()
                    if not self._queue and not self._reorder_buffer:
                        self._has_item.clear()
                    return chunk

                if self._closed:
                    if self._reorder_buffer:
                        sequence = min(self._reorder_buffer)
                        chunk = self._reorder_buffer.pop(sequence)
                        self._total_bytes -= chunk.byte_length
                        self._total_duration_ms -= chunk.duration_ms
                        self._metrics.total_chunks_processed += 1
                        self._update_metrics()
                        self._has_space.set()
                        return chunk
                    return None

                # Set/clear under the same lock as push to avoid missed wakeups.
                self._has_item.clear()

            remaining_timeout = None
            if timeout is not None:
                remaining_timeout = timeout - (time.monotonic() - started_at)
                if remaining_timeout <= 0:
                    return None
            try:
                await asyncio.wait_for(self._has_item.wait(), timeout=remaining_timeout)
            except asyncio.TimeoutError:
                return None

    async def close(self) -> None:
        """Prevent new input and wake waiting consumers and producers."""
        async with self._lock:
            self._closed = True
            self._has_item.set()
            self._has_space.set()

    def _update_metrics(self) -> None:
        self._metrics.buffered_chunks = self.size
        self._metrics.buffered_bytes = self._total_bytes
        self._metrics.buffered_duration_seconds = self.current_duration_seconds

    def get_metrics(self) -> BufferMetrics:
        """Return an independent snapshot of current counters and queue size."""
        self._update_metrics()
        return BufferMetrics(
            buffered_chunks=self._metrics.buffered_chunks,
            buffered_bytes=self._metrics.buffered_bytes,
            buffered_duration_seconds=self._metrics.buffered_duration_seconds,
            dropped_chunks=self._metrics.dropped_chunks,
            out_of_order_count=self._metrics.out_of_order_count,
            duplicate_chunks_count=self._metrics.duplicate_chunks_count,
            total_chunks_processed=self._metrics.total_chunks_processed,
        )

    def clear(self) -> None:
        """Discard all buffered chunks and reset sequence/deduplication state."""
        self._queue.clear()
        self._reorder_buffer.clear()
        self._seen_sequences.clear()
        self._seen_sequence_order.clear()
        self._expected_sequence = 0
        self._total_bytes = 0
        self._total_duration_ms = 0.0
        self._has_item.clear()
        self._has_space.set()
        self._update_metrics()
