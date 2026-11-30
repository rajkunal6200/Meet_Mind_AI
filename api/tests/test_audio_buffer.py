"""
Unit tests for AudioBuffer: sequence handling, deduplication, overflow policies,
and backpressure metrics.
"""

import asyncio
import pytest

from app.audio.base import AudioChunk
from app.audio.buffer import AudioBuffer, OverflowPolicy
from app.audio.exceptions import AudioBufferOverflowError, AudioStreamClosedError
from app.audio.formats import STANDARD_AUDIO_SPEC


def make_chunk(seq: int, duration_ms: float = 100.0, data_len: int = 3200) -> AudioChunk:
    """Helper to create dummy 16kHz 16-bit PCM chunks."""
    return AudioChunk(
        stream_id="test-stream",
        sequence_number=seq,
        timestamp_ms=float(seq * 100),
        duration_ms=duration_ms,
        data=b"\x00" * data_len,
        format_spec=STANDARD_AUDIO_SPEC,
    )


@pytest.mark.asyncio
class TestAudioBuffer:
    """Test suite for AudioBuffer."""

    async def test_push_and_pop_sequential(self) -> None:
        buffer = AudioBuffer(max_duration_seconds=5.0)

        c0 = make_chunk(0)
        c1 = make_chunk(1)
        c2 = make_chunk(2)

        assert await buffer.push(c0) is True
        assert await buffer.push(c1) is True
        assert await buffer.push(c2) is True

        assert buffer.size == 3
        assert buffer.current_duration_seconds == pytest.approx(0.3, rel=1e-2)

        out0 = await buffer.pop()
        assert out0 is not None
        assert out0.sequence_number == 0

        out1 = await buffer.pop()
        assert out1 is not None
        assert out1.sequence_number == 1

        out2 = await buffer.pop()
        assert out2 is not None
        assert out2.sequence_number == 2

        assert buffer.size == 0

    async def test_duplicate_chunk_rejected(self) -> None:
        buffer = AudioBuffer(max_duration_seconds=5.0)

        c0 = make_chunk(0)
        assert await buffer.push(c0) is True
        # Push duplicate
        assert await buffer.push(c0) is False

        metrics = buffer.get_metrics()
        assert metrics.duplicate_chunks_count == 1
        assert buffer.size == 1

    async def test_jitter_reordering(self) -> None:
        """Verify out-of-order chunks within reorder window are emitted in order."""
        buffer = AudioBuffer(max_duration_seconds=5.0, reorder_window_size=5)

        c0 = make_chunk(0)
        c1 = make_chunk(1)
        c2 = make_chunk(2)

        # Arrive out of order: 0, then 2, then 1
        await buffer.push(c0)
        await buffer.push(c2)
        await buffer.push(c1)

        metrics = buffer.get_metrics()
        assert metrics.out_of_order_count >= 1

        out0 = await buffer.pop()
        out1 = await buffer.pop()
        out2 = await buffer.pop()

        assert out0.sequence_number == 0
        assert out1.sequence_number == 1
        assert out2.sequence_number == 2

    async def test_overflow_policy_drop_oldest(self) -> None:
        # Capacity = 0.3 seconds (3 chunks of 100ms)
        buffer = AudioBuffer(max_duration_seconds=0.3, overflow_policy=OverflowPolicy.DROP_OLDEST)

        await buffer.push(make_chunk(0))
        await buffer.push(make_chunk(1))
        await buffer.push(make_chunk(2))

        # Pushing 4th chunk should drop oldest chunk (0)
        await buffer.push(make_chunk(3))

        metrics = buffer.get_metrics()
        assert metrics.dropped_chunks == 1

        # Next popped chunk should be seq 1
        first_out = await buffer.pop()
        assert first_out.sequence_number == 1

    async def test_overflow_policy_reject(self) -> None:
        buffer = AudioBuffer(max_duration_seconds=0.2, overflow_policy=OverflowPolicy.REJECT)

        await buffer.push(make_chunk(0))
        await buffer.push(make_chunk(1))

        # 3rd chunk exceeds 0.2s duration -> raises AudioBufferOverflowError
        with pytest.raises(AudioBufferOverflowError):
            await buffer.push(make_chunk(2))

    async def test_close_and_drain(self) -> None:
        buffer = AudioBuffer(max_duration_seconds=5.0)
        await buffer.push(make_chunk(0))
        await buffer.push(make_chunk(1))

        await buffer.close()
        assert buffer.is_closed is True

        # Popping should drain remaining items
        out0 = await buffer.pop()
        out1 = await buffer.pop()
        assert out0 is not None and out0.sequence_number == 0
        assert out1 is not None and out1.sequence_number == 1

        # Subsequent pop on empty closed buffer returns None
        assert await buffer.pop() is None

        # Pushing to closed buffer raises AudioStreamClosedError
        with pytest.raises(AudioStreamClosedError):
            await buffer.push(make_chunk(2))
