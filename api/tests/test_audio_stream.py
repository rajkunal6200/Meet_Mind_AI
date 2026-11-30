"""
Unit tests for AudioStream lifecycle, chunk ingestion, and sink dispatching.
"""

import asyncio
import pytest

from app.audio.base import AudioChunk, AudioSink, StreamStatus
from app.audio.exceptions import AudioStreamClosedError
from app.audio.formats import STANDARD_AUDIO_SPEC
from app.audio.stream import AudioStream


class MockSink(AudioSink):
    """Test audio sink that records received chunks."""

    def __init__(self):
        self.received_chunks: list[AudioChunk] = []
        self.closed = False

    async def write_chunk(self, chunk: AudioChunk) -> None:
        self.received_chunks.append(chunk)

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
class TestAudioStream:
    """Test suite for AudioStream."""

    async def test_stream_lifecycle(self) -> None:
        stream = AudioStream(
            stream_id="test-stream-1",
            meeting_id="meeting-1",
            user_id="user-1",
        )
        assert stream.status == StreamStatus.INITIALIZING

        await stream.start()
        assert stream.status == StreamStatus.STREAMING

        await stream.pause()
        assert stream.status == StreamStatus.PAUSED

        await stream.resume()
        assert stream.status == StreamStatus.STREAMING

        await stream.stop()
        assert stream.status == StreamStatus.STOPPED

    async def test_chunk_ingestion_and_sink_delivery(self) -> None:
        stream = AudioStream(
            stream_id="test-stream-2",
            meeting_id="meeting-2",
            user_id="user-2",
        )
        sink = MockSink()
        await stream.add_sink(sink)
        await stream.start()

        # Ingest 3 valid 16kHz mono PCM chunks (1600 samples = 3200 bytes each)
        chunk_data = b"\x00" * 3200
        for i in range(3):
            res = await stream.ingest_chunk(
                raw_data=chunk_data,
                sequence_number=i,
                timestamp_ms=float(i * 100),
            )
            assert res is not None

        # Give dispatcher loop time to pull and broadcast
        await asyncio.sleep(0.3)

        assert len(sink.received_chunks) == 3
        assert stream.metadata.total_chunks == 3
        assert stream.metadata.total_bytes == 3 * 3200

        await stream.stop()
        assert sink.closed is True

    async def test_ingest_after_stop_raises(self) -> None:
        stream = AudioStream(
            stream_id="test-stream-3",
            meeting_id="meeting-3",
            user_id="user-3",
        )
        await stream.start()
        await stream.stop()

        with pytest.raises(AudioStreamClosedError):
            await stream.ingest_chunk(b"\x00" * 3200, sequence_number=0)
