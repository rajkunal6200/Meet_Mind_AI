"""Tests for the local WhisperLive provider adapter; model inference is mocked."""

import asyncio
import json
from typing import Any

import pytest

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.exceptions import TranscriptionServiceError
from app.audio.formats import STANDARD_AUDIO_SPEC
from app.audio.manager import AudioStreamManager
from app.audio.transcription.events import TranscriptionEvent
from app.audio.transcription.manager import TranscriptionManager
from app.audio.transcription.providers.whisperlive import END_OF_AUDIO, WhisperLiveTranscriptionProvider


def make_metadata(meeting_id: str = "meeting-local", stream_id: str = "stream-local") -> AudioStreamMetadata:
    return AudioStreamMetadata(
        meeting_id=meeting_id,
        stream_id=stream_id,
        user_id="user-local",
        format_spec=STANDARD_AUDIO_SPEC,
    )


def make_chunk(stream_id: str = "stream-local", data: bytes = b"\x00\x00" * 1600) -> AudioChunk:
    return AudioChunk(
        stream_id=stream_id,
        sequence_number=0,
        timestamp_ms=1_800_000_000_000,
        duration_ms=100.0,
        data=data,
        format_spec=STANDARD_AUDIO_SPEC,
    )


class FakeWhisperLiveSocket:
    _CLOSED = object()

    def __init__(
        self,
        *,
        initialization_error: str | None = None,
        audio_response: dict[str, Any] | None = None,
    ) -> None:
        self.incoming: asyncio.Queue[str | object] = asyncio.Queue()
        self.sent: list[str | bytes] = []
        self.closed = False
        self.closed_event = asyncio.Event()
        self.initialization_error = initialization_error
        self.audio_response = audio_response
        self.uid: str | None = None

    async def send(self, value: str | bytes) -> None:
        self.sent.append(value)
        if isinstance(value, str):
            options = json.loads(value)
            self.uid = options["uid"]
            if self.initialization_error:
                await self.incoming.put(json.dumps({
                    "uid": self.uid,
                    "status": "ERROR",
                    "message": self.initialization_error,
                }))
            else:
                await self.incoming.put(json.dumps({
                    "uid": self.uid,
                    "message": "SERVER_READY",
                    "backend": "faster_whisper",
                }))
        elif value == END_OF_AUDIO:
            await self.finish()
        elif isinstance(value, bytes) and self.audio_response:
            await self.incoming.put(json.dumps({"uid": self.uid, **self.audio_response}))

    async def recv(self) -> str:
        value = await self.incoming.get()
        if value is self._CLOSED:
            raise RuntimeError("WebSocket closed")
        assert isinstance(value, str)
        return value

    def __aiter__(self) -> "FakeWhisperLiveSocket":
        return self

    async def __anext__(self) -> str:
        value = await self.incoming.get()
        if value is self._CLOSED:
            raise StopAsyncIteration
        assert isinstance(value, str)
        return value

    async def finish(self) -> None:
        if self.closed:
            return
        self.closed = True
        await self.incoming.put(self._CLOSED)
        self.closed_event.set()

    async def wait_closed(self) -> None:
        await self.closed_event.wait()

    async def close(self) -> None:
        await self.finish()


async def collect_events(provider: WhisperLiveTranscriptionProvider) -> list[TranscriptionEvent]:
    events: list[TranscriptionEvent] = []
    async for event in provider.receive_transcription_events():
        events.append(event)
    return events


@pytest.mark.asyncio
async def test_provider_initializes_local_model_and_streams_pcm16(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.audio.transcription.providers.whisperlive as local_module

    # Keep the auto-detect case independent of the developer's local .env.
    monkeypatch.setattr(local_module.settings, "LOCAL_STT_LANGUAGE", None)
    socket = FakeWhisperLiveSocket()
    called: dict[str, Any] = {}

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        called["url"] = url
        called["kwargs"] = kwargs
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    provider = WhisperLiveTranscriptionProvider()
    await provider.connect(make_metadata())

    assert provider.is_connected
    assert called["url"].startswith("ws://")
    options = json.loads(socket.sent[0])
    assert options["model"] == "tiny"
    assert options["language"] is None
    assert options["audio_format"] == "int16"
    assert options["use_vad"] is True

    chunk = make_chunk()
    await provider.send_audio(chunk)
    assert socket.sent[-1] == chunk.data
    await provider.close()
    assert socket.sent[-1] == END_OF_AUDIO
    assert socket.closed
    assert not provider.is_connected


@pytest.mark.asyncio
async def test_interim_final_timestamp_speaker_and_duplicate_final_handling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.whisperlive as local_module

    socket = FakeWhisperLiveSocket()

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    provider = WhisperLiveTranscriptionProvider()
    await provider.connect(make_metadata())
    task = asyncio.create_task(collect_events(provider))
    await asyncio.sleep(0)  # Let the provider receiver capture the socket before shutdown.
    final_segment = {
        "text": "Welcome to MeetMind.", "start": 0.2, "end": 1.1,
        "completed": True, "speaker": "SPEAKER_00", "words": [{"word": "Welcome"}],
    }
    interim_segment = {"text": "And this is", "start": 1.1, "end": 1.7, "completed": False}
    payload = {"uid": socket.uid, "segments": [final_segment, interim_segment]}
    await socket.incoming.put(json.dumps(payload))
    await socket.incoming.put(json.dumps(payload))  # WhisperLive repeats recent final segments.
    await socket.incoming.put(json.dumps({
        "uid": socket.uid,
        "segments": [final_segment, {**interim_segment, "text": "And this is live"}],
    }))
    await provider.close()
    events = await asyncio.wait_for(task, timeout=1.0)

    assert [event.is_final for event in events] == [True, False, False]
    assert [event.transcript_text for event in events] == [
        "Welcome to MeetMind.", "And this is", "And this is live",
    ]
    assert events[0].start_timestamp == 0.2
    assert events[0].end_timestamp == 1.1
    assert events[0].speaker_id == "SPEAKER_00"
    assert events[0].provider == "whisperlive"
    assert events[0].confidence is None


@pytest.mark.asyncio
async def test_provider_reports_connection_model_and_invalid_pcm_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.whisperlive as local_module

    async def failed_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        raise OSError("connection refused")

    monkeypatch.setattr(local_module.websockets, "connect", failed_connect)
    with pytest.raises(TranscriptionServiceError, match="Could not connect to the local WhisperLive server"):
        await WhisperLiveTranscriptionProvider().connect(make_metadata())

    rejected_socket = FakeWhisperLiveSocket(initialization_error="missing local model")

    async def error_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return rejected_socket

    monkeypatch.setattr(local_module.websockets, "connect", error_connect)
    with pytest.raises(TranscriptionServiceError, match="missing local model"):
        await WhisperLiveTranscriptionProvider().connect(make_metadata())

    valid_socket = FakeWhisperLiveSocket()

    async def good_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return valid_socket

    monkeypatch.setattr(local_module.websockets, "connect", good_connect)
    provider = WhisperLiveTranscriptionProvider()
    await provider.connect(make_metadata())
    with pytest.raises(TranscriptionServiceError, match="valid PCM16"):
        await provider.send_audio(make_chunk(data=b"\x00"))
    await provider.close()


@pytest.mark.asyncio
async def test_local_provider_surfaces_runtime_server_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.audio.transcription.providers.whisperlive as local_module

    socket = FakeWhisperLiveSocket()

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    provider = WhisperLiveTranscriptionProvider()
    await provider.connect(make_metadata())
    await socket.incoming.put(json.dumps({
        "uid": socket.uid, "status": "ERROR", "message": "inference failed",
    }))
    with pytest.raises(TranscriptionServiceError, match="inference failed"):
        await anext(provider.receive_transcription_events())
    await provider.close()


@pytest.mark.asyncio
async def test_provider_uses_requested_meeting_and_stream_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.audio.transcription.providers.whisperlive as local_module

    socket = FakeWhisperLiveSocket()

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    provider = WhisperLiveTranscriptionProvider()
    await provider.connect(make_metadata("meeting-private", "stream-private"))
    message = provider._events_from_message({
        "uid": socket.uid,
        "segments": [{"text": "Private words", "start": 0, "end": 1, "completed": True}],
    })
    assert message[0].meeting_id == "meeting-private"
    assert message[0].stream_id == "stream-private"
    await provider.close()


@pytest.mark.asyncio
async def test_manager_defaults_to_local_and_does_not_fall_back_when_it_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.whisperlive as local_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "TRANSCRIPTION_PROVIDER", "local")
    socket = FakeWhisperLiveSocket()

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    manager = TranscriptionManager()
    provider = await manager.connect(make_metadata())
    assert isinstance(provider, WhisperLiveTranscriptionProvider)
    await manager.close("meeting-local")

    async def failed_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        raise OSError("WhisperLive unavailable")

    monkeypatch.setattr(local_module.websockets, "connect", failed_connect)
    manager = TranscriptionManager()
    with pytest.raises(TranscriptionServiceError, match="Could not connect to the local WhisperLive server"):
        await manager.connect(make_metadata("meeting-failed", "stream-failed"))
    assert manager.get_provider("meeting-failed") is None


@pytest.mark.asyncio
async def test_audio_stream_manager_routes_chunks_and_events_to_local_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.whisperlive as local_module
    from app.core.config import settings

    monkeypatch.setattr(settings, "TRANSCRIPTION_PROVIDER", "local")
    socket = FakeWhisperLiveSocket(audio_response={
        "segments": [{"text": "Local live words", "start": 0, "end": 0.1, "completed": False}],
    })

    async def fake_connect(url: str, **kwargs: Any) -> FakeWhisperLiveSocket:
        return socket

    monkeypatch.setattr(local_module.websockets, "connect", fake_connect)
    manager = AudioStreamManager()
    received: list[TranscriptionEvent] = []
    arrived = asyncio.Event()

    async def on_event(event: TranscriptionEvent) -> None:
        received.append(event)
        arrived.set()

    manager.subscribe_transcription("meeting-routed", on_event)
    stream = await manager.get_or_create_stream("meeting-routed", "user-routed")
    assert manager.transcription_manager.get_provider("meeting-routed").name == "whisperlive"  # type: ignore[union-attr]
    await stream.ingest_chunk(b"\x00\x00" * 1600, sequence_number=0, timestamp_ms=0)
    await asyncio.wait_for(arrived.wait(), timeout=1.0)
    assert received[0].transcript_text == "Local live words"
    assert received[0].meeting_id == "meeting-routed"
    assert received[0].stream_id == stream.stream_id
    await manager.stop_stream_for_meeting("meeting-routed")
