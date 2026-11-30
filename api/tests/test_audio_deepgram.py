"""
Unit tests for Deepgram streaming client logic and message parsing.
"""

import json
import pytest

from app.audio.base import AudioStreamMetadata, TranscriptionEvent, TranscriptionEventType
from app.audio.exceptions import TranscriptionServiceError
from app.audio.providers.deepgram import DeepgramStreamingClient


@pytest.mark.asyncio
class TestDeepgramClient:
    """Test suite for DeepgramStreamingClient."""

    def test_url_construction(self) -> None:
        client = DeepgramStreamingClient(api_key="test_api_key_123")
        url = client._build_ws_url(sample_rate=16000, channels=1)

        assert "wss://api.deepgram.com/v1/listen" in url
        assert "encoding=linear16" in url
        assert "sample_rate=16000" in url
        assert "channels=1" in url
        assert "model=nova-2" in url
        assert "interim_results=true" in url

    async def test_missing_api_key_raises_error(self) -> None:
        client = DeepgramStreamingClient(api_key="")
        metadata = AudioStreamMetadata(stream_id="s1", meeting_id="m1", user_id="u1")

        with pytest.raises(TranscriptionServiceError) as exc_info:
            await client.connect(metadata)
        assert "DEEPGRAM_API_KEY is not configured" in str(exc_info.value)

    async def test_handle_results_message_final(self) -> None:
        client = DeepgramStreamingClient(api_key="mock_key")
        client._metadata = AudioStreamMetadata(stream_id="stream-deepgram", meeting_id="m1", user_id="u1")

        events: list[TranscriptionEvent] = []
        client.register_callback(lambda evt: events.append(evt) or asyncio.sleep(0))  # type: ignore

        deepgram_msg = {
            "type": "Results",
            "channel_index": [0, 1],
            "duration": 1.5,
            "start": 0.0,
            "is_final": True,
            "speech_final": True,
            "channel": {
                "alternatives": [
                    {
                        "transcript": "Welcome to MeetMind AI streaming transcription.",
                        "confidence": 0.98,
                        "words": [{"word": "welcome", "start": 0.1, "end": 0.5}],
                    }
                ]
            },
        }

        await client._handle_deepgram_message(deepgram_msg)

        assert len(events) == 1
        evt = events[0]
        assert evt.is_final is True
        assert evt.event_type == TranscriptionEventType.FINAL
        assert evt.transcript == "Welcome to MeetMind AI streaming transcription."
        assert evt.confidence == 0.98

    async def test_handle_results_message_partial(self) -> None:
        client = DeepgramStreamingClient(api_key="mock_key")
        client._metadata = AudioStreamMetadata(stream_id="stream-deepgram", meeting_id="m1", user_id="u1")

        events: list[TranscriptionEvent] = []
        client.register_callback(lambda evt: events.append(evt) or asyncio.sleep(0))  # type: ignore

        partial_msg = {
            "type": "Results",
            "is_final": False,
            "channel": {
                "alternatives": [
                    {"transcript": "Welcome to", "confidence": 0.85}
                ]
            },
        }

        await client._handle_deepgram_message(partial_msg)

        assert len(events) == 1
        evt = events[0]
        assert evt.is_final is False
        assert evt.event_type == TranscriptionEventType.PARTIAL
        assert evt.transcript == "Welcome to"
