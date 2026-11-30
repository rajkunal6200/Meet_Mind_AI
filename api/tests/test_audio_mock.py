"""
Unit tests for MockAudioSource and MockTranscriptionProvider.
"""

import asyncio
import pytest

from app.audio.base import AudioStreamMetadata, TranscriptionEvent, TranscriptionEventType
from app.audio.formats import STANDARD_AUDIO_SPEC
from app.audio.providers.mock_audio import MockAudioSource, MockTranscriptionProvider


@pytest.mark.asyncio
class TestMockAudioProvider:
    """Test suite for MockAudioSource and MockTranscriptionProvider."""

    async def test_mock_audio_chunk_generation(self) -> None:
        source = MockAudioSource(
            stream_id="mock-stream-1",
            chunk_duration_ms=100,
            spec=STANDARD_AUDIO_SPEC,
        )

        c0 = source.generate_chunk(is_speech=True)
        assert c0.stream_id == "mock-stream-1"
        assert c0.sequence_number == 0
        assert c0.duration_ms == 100.0
        assert len(c0.data) == 3200  # 1600 samples * 2 bytes = 3200 bytes
        assert c0.is_speech is True

        c1 = source.generate_chunk(is_speech=False)
        assert c1.sequence_number == 1
        assert len(c1.data) == 3200

    async def test_mock_transcription_provider_events(self) -> None:
        provider = MockTranscriptionProvider(
            script_lines=["Test sentence for mock transcription verification."]
        )
        metadata = AudioStreamMetadata(stream_id="stt-stream-1", meeting_id="m-1", user_id="u-1")
        await provider.connect(metadata)

        events: list[TranscriptionEvent] = []

        async def _on_event(evt: TranscriptionEvent):
            events.append(evt)

        provider.register_callback(_on_event)

        source = MockAudioSource(stream_id="stt-stream-1", chunk_duration_ms=100)

        # Feed 15 chunks (enough to trigger both interim partials and a final transcript)
        for _ in range(15):
            chunk = source.generate_chunk()
            await provider.write_chunk(chunk)

        assert len(events) >= 1
        # Check event structure
        first_evt = events[0]
        assert first_evt.stream_id == "stt-stream-1"
        assert first_evt.transcript != ""
        assert first_evt.speaker == "Alex Chen"

        await provider.close()
