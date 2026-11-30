"""
End-to-end tests for Audio REST API endpoints and authenticated WebSockets:
- /api/v1/meetings/{id}/audio/start
- /api/v1/meetings/{id}/audio/stop
- /api/v1/meetings/{id}/audio/status
- /ws/meetings/{id}/audio
- /ws/meetings/{id}/status
"""

import base64
import uuid
from fastapi import FastAPI
from httpx import AsyncClient
import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.security import create_access_token


async def create_user_and_meeting(async_client: AsyncClient, email: str, name: str) -> tuple[dict[str, str], str, str, str]:
    """Helper to create authenticated user and a mock meeting."""
    reg_payload = {
        "name": name,
        "email": email,
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    res = await async_client.post("/api/v1/auth/register", json=reg_payload)
    data = res.json()
    token = data["access_token"]
    user_id = data["user"]["id"]
    headers = {"Authorization": f"Bearer {token}"}

    meet_res = await async_client.post(
        "/api/v1/meetings",
        headers=headers,
        json={"title": "Audio Sync Session", "platform": "mock"},
    )
    meeting_id = meet_res.json()["id"]

    return headers, token, user_id, meeting_id


@pytest.mark.asyncio
class TestAudioRestEndpoints:
    """Tests for audio REST management endpoints."""

    async def test_start_and_stop_audio_stream(self, async_client: AsyncClient) -> None:
        headers, _, _, meeting_id = await create_user_and_meeting(
            async_client, "audio_owner@meetmind.ai", "Audio Owner"
        )

        # 1. Start audio stream
        start_res = await async_client.post(
            f"/api/v1/meetings/{meeting_id}/audio/start",
            headers=headers,
            json={"provider": "mock"},
        )
        assert start_res.status_code == 200
        start_data = start_res.json()
        assert start_data["status"] == "streaming"
        assert start_data["meeting_id"] == meeting_id

        # 2. Check status
        status_res = await async_client.get(
            f"/api/v1/meetings/{meeting_id}/audio/status",
            headers=headers,
        )
        assert status_res.status_code == 200
        status_data = status_res.json()
        assert status_data["is_streaming"] is True
        assert status_data["status"] == "streaming"

        # 3. Stop audio stream
        stop_res = await async_client.post(
            f"/api/v1/meetings/{meeting_id}/audio/stop",
            headers=headers,
        )
        assert stop_res.status_code == 200
        stop_data = stop_res.json()
        assert stop_data["status"] == "stopped"

        # 4. Re-check status
        status_res2 = await async_client.get(
            f"/api/v1/meetings/{meeting_id}/audio/status",
            headers=headers,
        )
        assert status_res2.json()["is_streaming"] is False

    async def test_cross_tenant_forbidden(self, async_client: AsyncClient) -> None:
        # User 1 creates meeting
        _, _, _, meeting_id = await create_user_and_meeting(
            async_client, "u1_audio@meetmind.ai", "User 1"
        )

        # User 2 tries to access audio
        headers2, _, _, _ = await create_user_and_meeting(
            async_client, "u2_audio@meetmind.ai", "User 2"
        )

        start_res = await async_client.post(
            f"/api/v1/meetings/{meeting_id}/audio/start",
            headers=headers2,
            json={"provider": "mock"},
        )
        assert start_res.status_code == 403


class TestAudioWebSockets:
    """Tests for WebSocket audio and status endpoints."""

    def test_audio_ws_missing_token_rejected(self, app: FastAPI) -> None:
        client = TestClient(app)
        fake_id = uuid.uuid4()
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/ws/meetings/{fake_id}/audio"):
                pass
        assert exc.value.code == 1008

    def test_audio_ws_cross_tenant_rejected(self, app: FastAPI) -> None:
        client = TestClient(app)
        # Register user A and create meeting
        u1_res = client.post(
            "/api/v1/auth/register",
            json={"name": "User A", "email": "a_ws@meetmind.ai", "password": "Password123!", "confirm_password": "Password123!"},
        )
        token_a = u1_res.json()["access_token"]
        m_res = client.post(
            "/api/v1/meetings",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"title": "A's Meeting", "platform": "mock"},
        )
        meeting_id = m_res.json()["id"]

        # Register user B
        u2_res = client.post(
            "/api/v1/auth/register",
            json={"name": "User B", "email": "b_ws@meetmind.ai", "password": "Password123!", "confirm_password": "Password123!"},
        )
        token_b = u2_res.json()["access_token"]

        # User B attempts to connect to User A's meeting WebSocket
        with pytest.raises(WebSocketDisconnect) as exc:
            with client.websocket_connect(f"/ws/meetings/{meeting_id}/audio?token={token_b}"):
                pass
        assert exc.value.code == 4003

    def test_audio_ws_streaming_success(self, app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> None:
        from app.core.config import settings

        monkeypatch.setattr(settings, "TRANSCRIPTION_PROVIDER", "mock")
        client = TestClient(app)
        reg_res = client.post(
            "/api/v1/auth/register",
            json={"name": "Tester", "email": "ws_tester@meetmind.ai", "password": "Password123!", "confirm_password": "Password123!"},
        )
        token = reg_res.json()["access_token"]
        meet_res = client.post(
            "/api/v1/meetings",
            headers={"Authorization": f"Bearer {token}"},
            json={"title": "WS Test Meeting", "platform": "mock"},
        )
        meeting_id = meet_res.json()["id"]

        with client.websocket_connect(f"/ws/meetings/{meeting_id}/audio?token={token}") as ws:
            # First message is connection acknowledgment
            ack = ws.receive_json()
            assert ack["type"] == "connected"
            assert ack["meeting_id"] == meeting_id

            # Send binary PCM chunk (3200 bytes = 100ms of 16kHz mono 16-bit PCM)
            chunk_bytes = b"\x00" * 3200
            ws.send_bytes(chunk_bytes)

            chunk_ack = ws.receive_json()
            assert chunk_ack["type"] == "ack"
            assert chunk_ack["seq"] == 0

            # Send JSON base64 frame
            b64_str = base64.b64encode(chunk_bytes).decode("ascii")
            ws.send_json({
                "type": "audio",
                "seq": 1,
                "timestamp_ms": 100.0,
                "data": b64_str,
            })

            json_ack = ws.receive_json()
            assert json_ack["type"] == "ack"
            assert json_ack["seq"] == 1
