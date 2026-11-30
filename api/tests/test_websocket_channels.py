"""Security, delivery, and isolation tests for the Phase 4C socket channels."""

import asyncio
from datetime import timedelta
import uuid

from fastapi import FastAPI
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token
from app.audio.manager import AudioStreamManager
from app.audio.manager import get_audio_stream_manager
from app.core.config import settings
from app.websockets.events import WebSocketEvent
from app.websockets.manager import WebSocketConnectionManager


def _register(client: TestClient, email: str, name: str = "Socket User") -> tuple[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": "Password123!", "confirm_password": "Password123!"},
    )
    assert response.status_code == 201
    token = response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    meeting_response = client.post(
        "/api/v1/meetings", headers=headers,
        json={"title": "Socket Test", "platform": "mock"},
    )
    assert meeting_response.status_code == 201
    return token, meeting_response.json()["id"]


def _protocols(token: str) -> list[str]:
    return ["meetmind.v1", f"bearer.{token}"]


class TestMeetingWebSocketSecurity:
    def test_transcription_socket_accepts_valid_subprotocol_jwt(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_valid@meetmind.ai")
            with client.websocket_connect(
                f"/ws/meetings/{meeting_id}/transcription", subprotocols=_protocols(token)
            ) as socket:
                assert socket.accepted_subprotocol == "meetmind.v1"
                event = socket.receive_json()
                assert event["type"] == "connection.established"
                assert event["meeting_id"] == meeting_id

    def test_missing_and_expired_tokens_are_rejected(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_expired@meetmind.ai")
            expired = create_access_token("invalid-user", "expired@meetmind.ai", expires_delta=timedelta(seconds=-1))
            for protocols in (None, _protocols(expired)):
                with pytest.raises(WebSocketDisconnect) as exc:
                    with client.websocket_connect(
                        f"/ws/meetings/{meeting_id}/status",
                        **({"subprotocols": protocols} if protocols else {}),
                    ):
                        pass
                assert exc.value.code == 1008
            assert token  # The meeting fixture is an active, valid identity.

    def test_foreign_user_cannot_connect_to_meeting(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            _, meeting_id = _register(client, "ws_owner@meetmind.ai", "Owner")
            foreign_token, _ = _register(client, "ws_foreign@meetmind.ai", "Foreign")
            with pytest.raises(WebSocketDisconnect) as exc:
                with client.websocket_connect(
                    f"/ws/meetings/{meeting_id}/status", subprotocols=_protocols(foreign_token)
                ):
                    pass
            assert exc.value.code == 4003

    def test_status_socket_receives_committed_meeting_lifecycle_events(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_lifecycle@meetmind.ai")
            with client.websocket_connect(
                f"/ws/meetings/{meeting_id}/status", subprotocols=_protocols(token)
            ) as socket:
                assert socket.receive_json()["type"] == "connection.established"
                response = client.post(
                    f"/api/v1/meetings/{meeting_id}/connect", headers={"Authorization": f"Bearer {token}"}
                )
                assert response.status_code == 200
                events = [socket.receive_json(), socket.receive_json()]
                assert any(event["type"] == "meeting.started" for event in events)
                lifecycle = next(event for event in events if event["type"] == "meeting.started")
                assert lifecycle["meeting_id"] == meeting_id

    def test_transcription_socket_forwards_interim_and_final_events(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_transcript@meetmind.ai")
            headers = {"Authorization": f"Bearer {token}"}
            started = client.post(
                f"/api/v1/meetings/{meeting_id}/audio/start", headers=headers, json={"provider": "mock"}
            )
            assert started.status_code == 200
            manager = get_audio_stream_manager()
            provider = manager.transcription_manager.get_provider(meeting_id)
            assert provider is not None

            try:
                with client.websocket_connect(
                    f"/ws/meetings/{meeting_id}/transcription", subprotocols=_protocols(token)
                ) as socket:
                    assert socket.receive_json()["type"] == "connection.established"

                    async def emit_interim() -> None:
                        await provider.inject_transcript(
                            "A live partial", is_final=False, start_timestamp=1.0,
                            end_timestamp=1.5, speaker_id="speaker-3",
                        )

                    client.portal.call(emit_interim)
                    interim = socket.receive_json()
                    assert interim["type"] == "transcription.interim"
                    assert interim["payload"]["transcript_text"] == "A live partial"
                    assert interim["payload"]["speaker_id"] == "speaker-3"
                    assert interim["payload"]["stream_id"] == started.json()["stream_id"]


                    async def emit_final() -> None:
                        await provider.inject_transcript(
                            "A completed sentence.", is_final=True, start_timestamp=1.0,
                            end_timestamp=2.0, speaker_id="speaker-3",
                        )

                    client.portal.call(emit_final)
                    final = socket.receive_json()
                    assert final["type"] == "transcription.final"
                    assert final["payload"]["transcript_text"] == "A completed sentence."
                    assert final["payload"]["confidence"] == 1.0
                    client.portal.call(emit_final)
                    assert socket.receive_json()["type"] == "transcription.final"
                    memory = client.get(f"/api/v1/meetings/{meeting_id}/memory",
                                        params={"minutes": 5, "search": "completed"}, headers=headers)
                    assert memory.status_code == 200
                    assert [s["text"] for s in memory.json()] == ["A completed sentence."]
                    assert memory.json()[0]["speaker"] == "speaker-3"
                    brief = client.get(f"/api/v1/meetings/{meeting_id}/brief",
                                       params={"question": "completed"}, headers=headers)
                    assert brief.status_code == 200
                    assert brief.json()["answers"] == memory.json()
                    assert brief.json()["tasks"] == []
                    for fmt, marker in (("md", b"A completed sentence."), ("pdf", b"%PDF"), ("docx", b"PK")):
                        report = client.get(f"/api/v1/meetings/{meeting_id}/report.{fmt}", headers=headers)
                        assert report.status_code == 200
                        assert marker in report.content
            finally:
                client.post(f"/api/v1/meetings/{meeting_id}/audio/stop", headers=headers)

    def test_oversized_client_messages_receive_error_and_close(self, app: FastAPI) -> None:
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_oversized@meetmind.ai")
            with client.websocket_connect(
                f"/ws/meetings/{meeting_id}/transcription", subprotocols=_protocols(token)
            ) as socket:
                assert socket.receive_json()["type"] == "connection.established"
                socket.send_text("x" * (16 * 1024 + 1))
                error = socket.receive_json()
                assert error["type"] == "connection.error"
                assert error["payload"]["code"] == "message_too_large"
                with pytest.raises(WebSocketDisconnect):
                    socket.receive_text()

    def test_binary_pcm16_is_forwarded_to_the_meeting_transcription_socket(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "DEEPGRAM_API_KEY", "")
        monkeypatch.setattr(settings, "TRANSCRIPTION_PROVIDER", "mock")
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_audio_route@meetmind.ai")
            manager = get_audio_stream_manager()
            protocols = _protocols(token)
            with client.websocket_connect(
                f"/ws/meetings/{meeting_id}/transcription", subprotocols=protocols,
            ) as transcript_socket:
                assert transcript_socket.receive_json()["type"] == "connection.established"
                with client.websocket_connect(
                    f"/ws/meetings/{meeting_id}/audio", subprotocols=protocols,
                ) as audio_socket:
                    assert audio_socket.accepted_subprotocol == "meetmind.v1"
                    connected = audio_socket.receive_json()
                    assert connected["type"] == "connected"
                    assert connected["encoding"] == "pcm_s16le"
                    provider = manager.transcription_manager.get_provider(meeting_id)
                    assert provider is not None

                    pcm_frame = b"\x00\x00" * 1600
                    for sequence in range(5):
                        audio_socket.send_json({
                            "type": "audio_chunk", "seq": sequence,
                            "timestamp_ms": 1_800_000_000_000 + sequence * 100,
                            "encoding": "pcm_s16le", "sample_rate": 16000,
                            "channels": 1, "bit_depth": 16, "byte_length": len(pcm_frame),
                        })
                        audio_socket.send_bytes(pcm_frame)
                        ack = audio_socket.receive_json()
                        assert ack["type"] == "ack"
                        assert ack["seq"] == sequence

                    async def wait_for_transcription_input() -> None:
                        for _ in range(100):
                            if provider.received_audio_chunks >= 5:
                                return
                            await asyncio.sleep(0.01)
                        raise AssertionError("AudioStreamManager did not route PCM chunks to transcription.")

                    client.portal.call(wait_for_transcription_input)
                    transcript = transcript_socket.receive_json()
                    assert transcript["type"] == "transcription.interim"
                    assert transcript["meeting_id"] == meeting_id
                    assert transcript["payload"]["provider"] == "mock"
                    assert transcript["payload"]["transcript_text"]

            client.post(
                f"/api/v1/meetings/{meeting_id}/audio/stop",
                headers={"Authorization": f"Bearer {token}"},
            )

    def test_audio_socket_rejects_invalid_pcm_metadata_and_oversized_frames(
        self, app: FastAPI, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(settings, "TRANSCRIPTION_PROVIDER", "mock")
        with TestClient(app) as client:
            token, meeting_id = _register(client, "ws_audio_invalid@meetmind.ai")
            protocols = _protocols(token)
            with client.websocket_connect(
                f"/ws/meetings/{meeting_id}/audio", subprotocols=protocols,
            ) as socket:
                assert socket.receive_json()["type"] == "connected"
                socket.send_json({
                    "type": "audio_chunk", "seq": 0, "timestamp_ms": 1234,
                    "encoding": "pcm_s16le", "sample_rate": 44100,
                    "channels": 1, "bit_depth": 16, "byte_length": 3200,
                })
                invalid_format = socket.receive_json()
                assert invalid_format["code"] == "INVALID_AUDIO_FORMAT"

                socket.send_json({
                    "type": "audio_chunk", "seq": 0, "timestamp_ms": 1234,
                    "encoding": "pcm_s16le", "sample_rate": 16000,
                    "channels": 1, "bit_depth": 16, "byte_length": 3200,
                })
                socket.send_bytes(b"\x00" * 1600)
                mismatch = socket.receive_json()
                assert mismatch["code"] == "CHUNK_LENGTH_MISMATCH"

                socket.send_bytes(b"\x00" * (settings.AUDIO_MAX_CHUNK_BYTES + 1))
                oversized = socket.receive_json()
                assert oversized["code"] == "PAYLOAD_TOO_LARGE"

            client.post(
                f"/api/v1/meetings/{meeting_id}/audio/stop",
                headers={"Authorization": f"Bearer {token}"},
            )


class _MemorySocket:
    def __init__(self) -> None:
        self.accepted = False
        self.sent: asyncio.Queue[str] = asyncio.Queue()
        self.closed = False

    async def accept(self, subprotocol: str | None = None) -> None:
        self.accepted = True

    async def send_text(self, message: str) -> None:
        await self.sent.put(message)

    async def close(self, code: int = 1000, reason: str | None = None) -> None:
        self.closed = True


@pytest.mark.asyncio
async def test_meeting_broadcasts_are_isolated_and_cleanup_is_idempotent() -> None:
    manager = WebSocketConnectionManager()
    meeting_a, meeting_b = str(uuid.uuid4()), str(uuid.uuid4())
    socket_a, socket_b = _MemorySocket(), _MemorySocket()
    connection_a = await manager.connect(socket_a, meeting_id=meeting_a, user_id="user-a")
    connection_b = await manager.connect(socket_b, meeting_id=meeting_b, user_id="user-b")
    assert connection_a and connection_b

    delivered = await manager.publish(WebSocketEvent(
        type="meeting.started", meeting_id=meeting_a, payload={"status": "connected"}
    ))
    assert delivered == 1
    event_a = await asyncio.wait_for(socket_a.sent.get(), timeout=1)
    assert '"meeting_id":"' + meeting_a + '"' in event_a
    assert socket_b.sent.empty()

    await manager.disconnect(connection_a)
    await manager.disconnect(connection_a)
    assert manager.connection_count(meeting_id=meeting_a) == 0
    assert manager.connection_count(meeting_id=meeting_b) == 1
    await manager.close_all()
    assert manager.connection_count() == 0


@pytest.mark.asyncio
async def test_invalid_or_cross_meeting_events_are_rejected() -> None:
    manager = WebSocketConnectionManager()
    socket = _MemorySocket()
    meeting_id = str(uuid.uuid4())
    connection_id = await manager.connect(socket, meeting_id=meeting_id, user_id="user")
    assert connection_id
    wrong_meeting = WebSocketEvent(type="meeting.started", meeting_id=str(uuid.uuid4()))
    assert await manager.send_to_connection(connection_id, wrong_meeting) is False
    assert await manager.publish({"type": "made.up", "meeting_id": meeting_id, "payload": {}}) == 0
    assert socket.sent.empty()
    await manager.close_all()


@pytest.mark.asyncio
async def test_connection_limits_reject_excess_clients() -> None:
    manager = WebSocketConnectionManager(max_connections_per_user=1, max_connections_per_meeting=1)
    first_socket, rejected_socket = _MemorySocket(), _MemorySocket()
    connection_id = await manager.connect(first_socket, meeting_id="meeting", user_id="user")
    assert connection_id
    rejected = await manager.connect(rejected_socket, meeting_id="meeting", user_id="user")
    assert rejected is None
    assert rejected_socket.closed
    assert manager.connection_count(meeting_id="meeting") == 1
    await manager.close_all()


@pytest.mark.asyncio
async def test_mock_transcription_manager_delivers_structured_speaker_events() -> None:
    manager = AudioStreamManager()
    meeting_id = str(uuid.uuid4())
    stream = await manager.get_or_create_stream(meeting_id, str(uuid.uuid4()), "mock")
    received: asyncio.Queue = asyncio.Queue()

    async def capture(event) -> None:
        await received.put(event)

    manager.subscribe_transcription(meeting_id, capture)
    provider = manager.transcription_manager.get_provider(meeting_id)
    assert provider is not None
    await provider.inject_transcript(
        "Mock transcript delivery works", is_final=False,
        start_timestamp=1.25, end_timestamp=2.5, confidence=0.91, speaker_id="speaker-1",
    )
    event = await asyncio.wait_for(received.get(), timeout=1)
    assert event.meeting_id == meeting_id
    assert event.stream_id == stream.stream_id
    assert event.transcript_text == "Mock transcript delivery works"
    assert event.is_final is False
    assert event.speaker_id == "speaker-1"
    assert event.start_timestamp == 1.25
    await manager.stop_all()
