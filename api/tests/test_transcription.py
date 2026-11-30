"""Unit tests for provider independent transcription and manager lifecycle."""

import asyncio
import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from app.audio.base import AudioChunk, AudioStreamMetadata, TranscriptionEventType
from app.audio.exceptions import TranscriptionServiceError
from app.audio.formats import STANDARD_AUDIO_SPEC
from app.audio.manager import AudioStreamManager
from app.audio.transcription.base import TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent
from app.audio.transcription.manager import TranscriptionManager
from app.audio.transcription.providers.deepgram import DeepgramTranscriptionProvider
from app.audio.transcription.providers.mock import MockTranscriptionProvider


def make_metadata(meeting_id: str, stream_id: str) -> AudioStreamMetadata:
    return AudioStreamMetadata(
        stream_id=stream_id,
        meeting_id=meeting_id,
        user_id=f"user-{meeting_id}",
        format_spec=STANDARD_AUDIO_SPEC,
    )


def make_chunk(stream_id: str, sequence: int = 0) -> AudioChunk:
    return AudioChunk(
        stream_id=stream_id,
        sequence_number=sequence,
        timestamp_ms=sequence * 100.0,
        duration_ms=100.0,
        data=b"\x00" * 3200,
        format_spec=STANDARD_AUDIO_SPEC,
    )


class FakeWebSocket:
    """Small async iterable socket fake; no Deepgram network calls are made."""

    _CLOSE = object()

    def __init__(self) -> None:
        self.sent: list[str | bytes] = []
        self.incoming: asyncio.Queue[str | object] = asyncio.Queue()
        self.closed = False

    async def send(self, value: str | bytes) -> None:
        self.sent.append(value)

    async def close(self) -> None:
        if not self.closed:
            self.closed = True
            await self.incoming.put(self._CLOSE)

    def __aiter__(self) -> "FakeWebSocket":
        return self

    async def __anext__(self) -> str:
        value = await self.incoming.get()
        if value is self._CLOSE:
            raise StopAsyncIteration
        assert isinstance(value, str)
        return value


def test_transcription_provider_interface_is_abstract() -> None:
    with pytest.raises(TypeError):
        TranscriptionProvider()  # type: ignore[abstract]


@pytest.mark.asyncio
async def test_mock_provider_lifecycle_and_injected_events() -> None:
    provider = MockTranscriptionProvider(script_lines=[])
    metadata = make_metadata("meeting-a", "stream-a")
    await provider.connect(metadata)
    assert provider.is_connected

    iterator = provider.receive_transcription_events()
    await provider.inject_transcript(
        "A partial phrase",
        is_final=False,
        start_timestamp=1.0,
        end_timestamp=1.5,
        confidence=0.75,
        speaker_id=2,
    )
    event = await anext(iterator)

    assert event.meeting_id == "meeting-a"
    assert event.stream_id == "stream-a"
    assert event.transcript_text == "A partial phrase"
    assert event.is_final is False
    assert event.speaker_id == 2
    assert event.provider == "mock"
    assert event.start_timestamp == 1.0
    assert event.end_timestamp == 1.5

    await provider.close()
    assert provider.is_connected is False
    with pytest.raises(TranscriptionServiceError):
        await provider.inject_transcript("closed", is_final=True)


@pytest.mark.asyncio
async def test_mock_provider_generates_interim_and_final_events_from_audio() -> None:
    provider = MockTranscriptionProvider(script_lines=["A controlled test sentence."])
    await provider.connect(make_metadata("meeting-a", "stream-a"))
    events: list[TranscriptionEvent] = []
    event_task = asyncio.create_task(_collect(provider, events))

    for sequence in range(15):
        await provider.send_audio(make_chunk("stream-a", sequence))
    await provider.close()
    await event_task

    assert [event.is_final for event in events] == [False, False, True]
    assert events[-1].transcript_text == "A controlled test sentence."


async def _collect(provider: TranscriptionProvider, events: list[TranscriptionEvent]) -> None:
    async for event in provider.receive_transcription_events():
        events.append(event)


@pytest.mark.asyncio
async def test_missing_deepgram_credentials_select_mock_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "DEEPGRAM_API_KEY", "")
    manager = TranscriptionManager()
    provider = await manager.connect(make_metadata("meeting-a", "stream-a"), "deepgram")

    assert isinstance(provider, MockTranscriptionProvider)
    await manager.close("meeting-a")


def test_deepgram_url_supports_stream_format_interim_results_and_diarization() -> None:
    provider = DeepgramTranscriptionProvider(
        api_key="server-only-secret",
        model="nova-3",
        language="en-US",
        diarization_enabled=True,
    )
    url = provider._build_ws_url(sample_rate=48000, channels=2)
    query = parse_qs(urlparse(url).query)

    assert url.startswith("wss://api.deepgram.com/v1/listen?")
    assert "server-only-secret" not in url
    assert query["encoding"] == ["linear16"]
    assert query["sample_rate"] == ["48000"]
    assert query["channels"] == ["2"]
    assert query["model"] == ["nova-3"]
    assert query["language"] == ["en-US"]
    assert query["interim_results"] == ["true"]
    assert query["diarize_model"] == ["latest"]


@pytest.mark.asyncio
async def test_deepgram_connect_transmits_audio_and_parses_interim_final_and_speaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.deepgram as deepgram_module

    socket = FakeWebSocket()
    connection_arguments: dict[str, object] = {}

    async def fake_connect(url: str, **kwargs: object) -> FakeWebSocket:
        connection_arguments.update(url=url, **kwargs)
        return socket

    monkeypatch.setattr(deepgram_module.websockets, "connect", fake_connect)
    provider = DeepgramTranscriptionProvider(api_key="server-only-secret", diarization_enabled=True)
    await provider.connect(make_metadata("meeting-a", "stream-a"))
    assert provider.is_connected
    assert "Token server-only-secret" == connection_arguments["additional_headers"]["Authorization"]  # type: ignore[index]

    chunk = make_chunk("stream-a")
    await provider.send_audio(chunk)
    assert socket.sent == [chunk.data]

    await socket.incoming.put(json.dumps({
        "type": "Results",
        "start": 0.0,
        "duration": 0.4,
        "is_final": False,
        "channel": {"alternatives": [{"transcript": "MeetMind is", "confidence": 0.81}]},
    }))
    await socket.incoming.put(json.dumps({
        "type": "Results",
        "start": 0.4,
        "duration": 0.6,
        "is_final": True,
        "channel": {
            "alternatives": [{
                "transcript": "MeetMind is ready.",
                "confidence": 0.97,
                "words": [
                    {"word": "MeetMind", "start": 0.4, "end": 0.7, "speaker": 4},
                    {"word": "ready", "start": 0.8, "end": 1.0, "speaker": 4},
                ],
            }]
        },
    }))
    events: list[TranscriptionEvent] = []
    receiver = asyncio.create_task(_collect(provider, events))
    await asyncio.sleep(0)
    await provider.close()
    await asyncio.wait_for(receiver, timeout=1.0)

    assert [event.is_final for event in events] == [False, True]
    assert events[0].transcript_text == "MeetMind is"
    assert events[0].meeting_id == "meeting-a"
    assert events[0].stream_id == "stream-a"
    assert events[0].provider == "deepgram"
    assert events[1].speaker_id == 4
    assert events[1].start_timestamp == 0.4
    assert events[1].end_timestamp == 1.0
    assert events[1].confidence == 0.97
    assert json.loads(socket.sent[-1]) == {"type": "CloseStream"}
    assert socket.closed
    assert not provider.is_connected


@pytest.mark.asyncio
async def test_deepgram_missing_credentials_and_connection_failures_are_safe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.deepgram as deepgram_module

    with pytest.raises(TranscriptionServiceError, match="DEEPGRAM_API_KEY is not configured"):
        await DeepgramTranscriptionProvider(api_key="").connect(make_metadata("meeting-a", "stream-a"))

    async def failed_connect(url: str, **kwargs: object) -> FakeWebSocket:
        error = OSError("connection refused")
        error.response = SimpleNamespace(
            headers={"dg-error": "Unauthorized", "dg-request-id": "request-123"},
            status_code=401,
        )
        raise error

    monkeypatch.setattr(deepgram_module.websockets, "connect", failed_connect)
    provider = DeepgramTranscriptionProvider(api_key="server-only-secret")
    with pytest.raises(TranscriptionServiceError) as exc_info:
        await provider.connect(make_metadata("meeting-a", "stream-a"))

    assert exc_info.value.details == {
        "provider_error": "Unauthorized",
        "request_id": "request-123",
        "status_code": 401,
    }
    assert "server-only-secret" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_deepgram_api_errors_are_exposed_as_provider_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.audio.transcription.providers.deepgram as deepgram_module

    socket = FakeWebSocket()

    async def fake_connect(url: str, **kwargs: object) -> FakeWebSocket:
        return socket

    monkeypatch.setattr(deepgram_module.websockets, "connect", fake_connect)
    provider = DeepgramTranscriptionProvider(api_key="test-key")
    await provider.connect(make_metadata("meeting-a", "stream-a"))
    await socket.incoming.put(json.dumps({
        "type": "Error",
        "description": "Invalid model",
    }))

    with pytest.raises(TranscriptionServiceError, match="Invalid model"):
        await anext(provider.receive_transcription_events())
    await provider.close()


@pytest.mark.asyncio
async def test_deepgram_sends_text_keepalive_frames_during_idle_periods(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.audio.transcription.providers.deepgram as deepgram_module

    socket = FakeWebSocket()

    async def fake_connect(url: str, **kwargs: object) -> FakeWebSocket:
        return socket

    monkeypatch.setattr(deepgram_module.websockets, "connect", fake_connect)
    provider = DeepgramTranscriptionProvider(api_key="test-key", keepalive_interval_seconds=0.01)
    await provider.connect(make_metadata("meeting-a", "stream-a"))
    await asyncio.sleep(0.03)
    await provider.close()

    assert any(
        isinstance(payload, str) and json.loads(payload) == {"type": "KeepAlive"}
        for payload in socket.sent
    )


@pytest.mark.asyncio
async def test_audio_stream_manager_routes_mock_provider_events() -> None:
    manager = AudioStreamManager()
    events: list[TranscriptionEvent] = []
    event_received = asyncio.Event()

    async def on_event(event: TranscriptionEvent) -> None:
        events.append(event)
        event_received.set()

    manager.subscribe_transcription("meeting-a", on_event)
    stream = await manager.get_or_create_stream("meeting-a", "user-a", provider_preference="mock")
    provider = manager.transcription_manager.get_provider("meeting-a")
    assert isinstance(provider, MockTranscriptionProvider)

    await stream.ingest_chunk(b"\x00" * 3200, sequence_number=0, timestamp_ms=0)
    await asyncio.wait_for(_wait_for_audio(provider), timeout=1.0)
    await provider.inject_transcript("manager integration", is_final=True)
    await asyncio.wait_for(event_received.wait(), timeout=1.0)

    assert events[0].meeting_id == "meeting-a"
    assert events[0].stream_id == stream.stream_id
    assert events[0].transcript == "manager integration"
    assert events[0].event_type == TranscriptionEventType.FINAL
    await manager.stop_stream_for_meeting("meeting-a")


async def _wait_for_audio(provider: MockTranscriptionProvider) -> None:
    while provider.received_audio_chunks == 0:
        await asyncio.sleep(0)


@pytest.mark.asyncio
async def test_concurrent_meeting_sessions_are_isolated() -> None:
    manager = TranscriptionManager()
    received: dict[str, list[TranscriptionEvent]] = {"meeting-a": [], "meeting-b": []}
    received_events = {meeting_id: asyncio.Event() for meeting_id in received}

    async def callback_for(meeting_id: str, event: TranscriptionEvent) -> None:
        received[meeting_id].append(event)
        received_events[meeting_id].set()

    providers: dict[str, MockTranscriptionProvider] = {}
    for meeting_id, stream_id in (("meeting-a", "stream-a"), ("meeting-b", "stream-b")):
        provider = await manager.connect(
            make_metadata(meeting_id, stream_id),
            "mock",
            on_event=lambda event, key=meeting_id: callback_for(key, event),
        )
        assert isinstance(provider, MockTranscriptionProvider)
        providers[meeting_id] = provider

    await asyncio.gather(
        providers["meeting-a"].inject_transcript("private A", is_final=True),
        providers["meeting-b"].inject_transcript("private B", is_final=False),
    )
    await asyncio.gather(*(event.wait() for event in received_events.values()))

    assert [(event.meeting_id, event.transcript) for event in received["meeting-a"]] == [
        ("meeting-a", "private A")
    ]
    assert [(event.meeting_id, event.transcript) for event in received["meeting-b"]] == [
        ("meeting-b", "private B")
    ]
    with pytest.raises(TranscriptionServiceError, match="does not belong"):
        await manager.send_audio("meeting-a", make_chunk("stream-b"))
    await manager.close_all()


class FailingProvider(TranscriptionProvider):
    def __init__(self) -> None:
        self.closed = False

    @property
    def name(self) -> str:
        return "failing"

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        raise TranscriptionServiceError("connection rejected", stream_id=metadata.stream_id)

    async def send_audio(self, chunk: AudioChunk) -> None:
        raise AssertionError("send_audio must not be called")

    async def receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        if False:
            yield TranscriptionEvent(
                meeting_id="",
                stream_id="",
                transcript_text="",
                is_final=False,
                provider="failing",
            )

    async def close(self) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_manager_cleans_up_failed_provider_connection() -> None:
    provider = FailingProvider()
    manager = TranscriptionManager(provider_factories={"failing": lambda: provider})

    with pytest.raises(TranscriptionServiceError, match="connection rejected"):
        await manager.connect(make_metadata("meeting-a", "stream-a"), "failing")

    assert provider.closed
    assert manager.active_meeting_ids == ()
