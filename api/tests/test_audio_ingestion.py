"""Tests for the initial audio provider and ingestion foundation."""

import asyncio

import pytest

from app.audio.base import AudioChunk, AudioProvider, AudioSink, StreamStatus
from app.audio.buffer import AudioBuffer, OverflowPolicy
from app.audio.exceptions import UnsupportedAudioFormatError
from app.audio.formats import (
    AudioFormat,
    AudioFormatSpec,
    STANDARD_AUDIO_SPEC,
    validate_pcm16_chunk,
)
from app.audio.manager import AudioStreamManager
from app.audio.providers.mock_audio import MockAudioProvider
from app.audio.stream import AudioStream


def make_chunk(sequence: int, *, stream_id: str = "stream-1") -> AudioChunk:
    return AudioChunk(
        stream_id=stream_id,
        sequence_number=sequence,
        timestamp_ms=sequence * 100.0,
        duration_ms=100.0,
        data=b"\x00" * 3200,
        format_spec=STANDARD_AUDIO_SPEC,
    )


class RecordingSink(AudioSink):
    def __init__(self) -> None:
        self.chunks: list[AudioChunk] = []
        self.closed = False

    async def write_chunk(self, chunk: AudioChunk) -> None:
        self.chunks.append(chunk)

    async def close(self) -> None:
        self.closed = True


def test_audio_provider_is_an_abstract_chunk_source() -> None:
    with pytest.raises(TypeError):
        AudioProvider()  # type: ignore[abstract]


def test_pcm16_validation_rejects_non_pcm_encoding() -> None:
    webm_spec = AudioFormatSpec(format=AudioFormat.WEBM)

    with pytest.raises(UnsupportedAudioFormatError, match="Only PCM16"):
        validate_pcm16_chunk(b"\x00\x00", webm_spec)


@pytest.mark.asyncio
async def test_mock_audio_provider_generates_sequenced_timestamped_pcm() -> None:
    provider = MockAudioProvider(stream_id="mock-1", chunk_duration_ms=20)
    await provider.start()

    generator = provider.stream_chunks()
    first = await anext(generator)
    second = await anext(generator)
    await provider.stop()
    await generator.aclose()

    assert first.sequence_number == 0
    assert second.sequence_number == 1
    assert first.timestamp_ms > 0
    assert second.timestamp_ms > 0
    assert first.format_spec == STANDARD_AUDIO_SPEC
    assert len(first.data) == 640
    assert provider.is_running is False


@pytest.mark.asyncio
async def test_audio_buffer_backpressure_waits_until_a_chunk_is_removed() -> None:
    buffer = AudioBuffer(
        max_duration_seconds=0.1,
        max_buffer_bytes=3200,
        overflow_policy=OverflowPolicy.BACKPRESSURE,
    )
    assert await buffer.push(make_chunk(0))

    blocked_push = asyncio.create_task(buffer.push(make_chunk(1)))
    await asyncio.sleep(0)
    assert not blocked_push.done()

    assert (await buffer.pop()).sequence_number == 0  # type: ignore[union-attr]
    assert await asyncio.wait_for(blocked_push, timeout=0.5)
    assert (await buffer.pop()).sequence_number == 1  # type: ignore[union-attr]


@pytest.mark.asyncio
async def test_backpressure_releases_jitter_buffer_to_avoid_a_sequence_gap_deadlock() -> None:
    buffer = AudioBuffer(
        max_duration_seconds=0.2,
        overflow_policy=OverflowPolicy.BACKPRESSURE,
        reorder_window_size=8,
    )
    assert await buffer.push(make_chunk(1))
    assert await buffer.push(make_chunk(2))

    missing_predecessor = asyncio.create_task(buffer.push(make_chunk(0)))
    released = await asyncio.wait_for(buffer.pop(), timeout=0.5)
    assert released is not None and released.sequence_number == 1
    # Sequence zero arrived after capacity pressure forced sequence one out.
    assert await asyncio.wait_for(missing_predecessor, timeout=0.5) is False


@pytest.mark.asyncio
async def test_audio_buffer_drops_a_chunk_larger_than_its_total_capacity() -> None:
    buffer = AudioBuffer(max_duration_seconds=0.1, max_buffer_bytes=3200)
    oversized = AudioChunk(
        stream_id="stream-1",
        sequence_number=0,
        timestamp_ms=0,
        duration_ms=100,
        data=b"\x00" * 3202,
        format_spec=STANDARD_AUDIO_SPEC,
    )

    assert await buffer.push(oversized) is False
    assert buffer.size == 0
    assert buffer.get_metrics().dropped_chunks == 1


@pytest.mark.asyncio
async def test_stream_shutdown_drains_pending_chunks_before_closing_sink() -> None:
    stream = AudioStream(stream_id="stream-1", meeting_id="meeting-1", user_id="user-1")
    sink = RecordingSink()
    await stream.add_sink(sink)
    await stream.start()
    for sequence in range(3):
        await stream.ingest_chunk(
            b"\x00" * 3200,
            sequence_number=sequence,
            timestamp_ms=sequence * 100.0,
        )

    await stream.stop()

    assert stream.status == StreamStatus.STOPPED
    assert [chunk.sequence_number for chunk in sink.chunks] == [0, 1, 2]
    assert sink.closed
    assert stream.buffer.size == 0


@pytest.mark.asyncio
async def test_manager_starts_and_stops_audio_provider() -> None:
    manager = AudioStreamManager()
    audio_provider = MockAudioProvider(stream_id="manager-stream", chunk_duration_ms=5)
    stream = await manager.start_stream(
        meeting_id="meeting-1",
        user_id="user-1",
        audio_provider=audio_provider,
        provider_preference="mock",
    )
    sink = RecordingSink()
    await stream.add_sink(sink)
    await asyncio.sleep(0.04)

    stopped_stream = await manager.stop_stream_for_meeting("meeting-1")

    assert stopped_stream is stream
    assert stream.status == StreamStatus.STOPPED
    assert audio_provider.is_running is False
    assert stream.metadata.total_chunks > 0
    assert sink.chunks
    assert sink.closed
    assert manager.get_stream_for_meeting("meeting-1") is None
