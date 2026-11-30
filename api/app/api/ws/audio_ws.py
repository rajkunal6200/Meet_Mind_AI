"""
Authenticated WebSocket endpoints for real-time audio chunk streaming and status events:
- /ws/meetings/{meeting_id}/audio
- /ws/meetings/{meeting_id}/status
"""

import base64
import json
import math
import re
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audio.exceptions import AudioError
from app.audio.formats import AudioFormat, AudioFormatSpec, STANDARD_AUDIO_SPEC
from app.audio.manager import get_audio_stream_manager
from app.core.config import settings
from app.core.logging import get_logger
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.meeting import Meeting
from app.models.user import User
from app.websockets.manager import get_websocket_manager

logger = get_logger(__name__)

ws_router = APIRouter(prefix="/ws/meetings/{meeting_id}", tags=["Audio WebSockets"])


async def _authenticate_ws(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    db: AsyncSession,
    token: str | None = None,
) -> tuple[User | None, Meeting | None]:
    """
    Validates JWT token from query parameters or Authorization header,
    verifies user activity, and enforces strict meeting ownership.
    """
    # 1. Resolve token
    effective_token = token or websocket.query_params.get("token")
    if not effective_token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.startswith("Bearer "):
            effective_token = auth_header[7:].strip()
    if not effective_token:
        effective_token = next(
            (
                protocol[len("bearer."):]
                for protocol in websocket.scope.get("subprotocols", [])
                if protocol.startswith("bearer.")
            ),
            None,
        )

    if not effective_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing authentication token")
        return None, None

    # 2. Decode JWT
    payload = decode_access_token(effective_token)
    if not payload:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid or expired token")
        return None, None

    user_id_str = payload.get("sub")
    if not user_id_str:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token claims")
        return None, None

    try:
        user_id = uuid.UUID(user_id_str)
    except ValueError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid user ID format")
        return None, None

    # 3. Query user
    u_stmt = select(User).where(User.id == user_id, User.is_active == True)  # noqa: E712
    user = (await db.execute(u_stmt)).scalar_one_or_none()
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="User inactive or not found")
        return None, None

    # 4. Query meeting and verify ownership
    m_stmt = select(Meeting).where(Meeting.id == meeting_id)
    meeting = (await db.execute(m_stmt)).scalar_one_or_none()
    if not meeting:
        await websocket.close(code=4004, reason="Meeting not found")
        return None, None

    if meeting.user_id != user.id:
        await websocket.close(code=4003, reason="Forbidden: You do not own this meeting")
        return None, None

    return user, meeting


@ws_router.websocket("/audio")
async def ws_audio_stream(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    token: str | None = Query(default=None),
    language: str | None = Query(default=None, max_length=35),
    db: AsyncSession = Depends(get_db),
):
    """
    WebSocket endpoint for streaming raw audio chunks directly to MeetMind AI.
    Accepts raw binary PCM frames or JSON-encoded payloads.
    Enforces payload limits, validates sequence order, and pipes audio to the ingestion engine.
    """
    user, meeting = await _authenticate_ws(websocket, meeting_id, db, token)
    if not user or not meeting:
        return

    meeting_str = str(meeting_id)
    selected_language = language.strip() if language else None
    if selected_language and selected_language.lower() != "auto" and not re.fullmatch(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*", selected_language):
        await websocket.close(code=1008, reason="Invalid transcription language")
        return
    ws_manager = get_websocket_manager()
    connection_id = await ws_manager.connect(
        websocket,
        meeting_id=meeting_str,
        user_id=str(user.id),
        channel="audio",
        subprotocol=(
            "meetmind.v1"
            if "meetmind.v1" in websocket.scope.get("subprotocols", [])
            else None
        ),
    )
    if not connection_id:
        return
    manager = get_audio_stream_manager()

    try:
        stream = await manager.get_or_create_stream(
            meeting_id=meeting_str,
            user_id=str(user.id),
            # The configured provider defaults to local WhisperLive and never silently
            # changes to mock when local inference is unavailable.
            provider_preference=settings.TRANSCRIPTION_PROVIDER,
            target_spec=STANDARD_AUDIO_SPEC,
            language_preference=selected_language,
        )
    except Exception as exc:
        logger.error(
            "Audio WebSocket could not initialize a transcription stream",
            meeting_id=meeting_str,
            error=str(exc),
        )
        try:
            message = (
                exc.message
                if isinstance(exc, AudioError)
                else "The configured transcription provider could not be initialized."
            )
            await websocket.send_json({
                "type": "error",
                "code": "TRANSCRIPTION_PROVIDER_UNAVAILABLE",
                "message": message,
            })
        except Exception:
            pass
        await websocket.close(code=1011, reason="Audio stream initialization failed")
        await ws_manager.disconnect(connection_id, close_socket=False)
        return

    try:
        await websocket.send_json({
            "type": "connected",
            "stream_id": stream.stream_id,
            "meeting_id": meeting_str,
            "status": stream.status.value,
            "sample_rate": stream.target_spec.sample_rate,
            "channels": stream.target_spec.channels,
            "encoding": "pcm_s16le",
            "transcription_provider": (
                manager.transcription_manager.get_provider(meeting_str).name
                if manager.transcription_manager.get_provider(meeting_str)
                else "unavailable"
            ),
            "transcription_model": (
                getattr(manager.transcription_manager.get_provider(meeting_str), "model", None)
            ),
        })
    except Exception:
        await ws_manager.disconnect(connection_id, close_socket=False)
        return

    seq_counter = 0
    pending_audio_header: dict[str, int | float] | None = None

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break

            # 1. Handle binary audio chunks
            if "bytes" in message:
                raw_bytes = message["bytes"] or b""
                if not raw_bytes:
                    pending_audio_header = None
                    await websocket.send_json({"type": "error", "code": "INVALID_AUDIO", "message": "Audio chunk cannot be empty."})
                    continue
                if len(raw_bytes) > settings.AUDIO_MAX_CHUNK_BYTES:
                    pending_audio_header = None
                    await websocket.send_json({
                        "type": "error",
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": f"Chunk exceeds maximum size of {settings.AUDIO_MAX_CHUNK_BYTES} bytes.",
                    })
                    continue

                chunk_sequence = seq_counter
                timestamp_ms = None
                source_spec = None
                if pending_audio_header is not None:
                    header = pending_audio_header
                    pending_audio_header = None
                    if len(raw_bytes) != header["byte_length"]:
                        await websocket.send_json({"type": "error", "code": "CHUNK_LENGTH_MISMATCH", "message": "Audio chunk length did not match its header."})
                        continue
                    chunk_sequence = int(header["seq"])
                    timestamp_ms = float(header["timestamp_ms"])
                    source_spec = AudioFormatSpec(
                        sample_rate=int(header["sample_rate"]), channels=int(header["channels"]),
                        bit_depth=16, format=AudioFormat.PCM16,
                    )

                try:
                    await stream.ingest_chunk(
                        raw_data=raw_bytes,
                        sequence_number=chunk_sequence,
                        timestamp_ms=timestamp_ms,
                        source_spec=source_spec,
                    )
                except AudioError as exc:
                    await websocket.send_json({"type": "error", "code": "INVALID_AUDIO", "message": exc.message})
                    continue
                seq_counter = max(seq_counter + 1, chunk_sequence + 1)

                await websocket.send_json({
                    "type": "ack",
                    "seq": chunk_sequence,
                    "buffered_seconds": stream.buffer.current_duration_seconds,
                })

            # 2. Handle JSON control & base64 audio frames
            elif "text" in message and message["text"]:
                if len(message["text"].encode("utf-8")) > settings.AUDIO_MAX_CHUNK_BYTES * 2:
                    pending_audio_header = None
                    await websocket.send_json({"type": "error", "code": "PAYLOAD_TOO_LARGE", "message": "Control message is too large."})
                    continue
                try:
                    payload = json.loads(message["text"])
                except json.JSONDecodeError:
                    await websocket.send_json({"type": "error", "code": "INVALID_JSON", "message": "Audio message must contain valid JSON."})
                    continue
                if not isinstance(payload, dict):
                    await websocket.send_json({"type": "error", "code": "INVALID_MESSAGE", "message": "Audio message must be a JSON object."})
                    continue

                msg_type = payload.get("type")

                if msg_type == "audio_chunk":
                    if pending_audio_header is not None:
                        await websocket.send_json({"type": "error", "code": "MISSING_AUDIO_DATA", "message": "The previous chunk header had no binary audio frame."})
                        pending_audio_header = None
                        continue
                    seq = payload.get("seq")
                    timestamp_ms = payload.get("timestamp_ms")
                    sample_rate = payload.get("sample_rate")
                    channels = payload.get("channels")
                    byte_length = payload.get("byte_length")
                    valid_header = (
                        payload.get("encoding") == "pcm_s16le"
                        and payload.get("bit_depth", 16) == 16
                        and isinstance(seq, int) and not isinstance(seq, bool) and seq >= 0
                        and isinstance(timestamp_ms, (int, float)) and not isinstance(timestamp_ms, bool)
                        and math.isfinite(float(timestamp_ms))
                        and sample_rate == stream.target_spec.sample_rate
                        and channels == stream.target_spec.channels
                        and isinstance(byte_length, int) and not isinstance(byte_length, bool)
                        and 0 < byte_length <= settings.AUDIO_MAX_CHUNK_BYTES
                        and byte_length % stream.target_spec.bytes_per_frame == 0
                    )
                    if not valid_header:
                        await websocket.send_json({"type": "error", "code": "INVALID_AUDIO_FORMAT", "message": "Expected bounded PCM16 audio matching the active stream format."})
                        continue
                    pending_audio_header = {
                        "seq": seq,
                        "timestamp_ms": float(timestamp_ms),
                        "sample_rate": int(sample_rate),
                        "channels": int(channels),
                        "byte_length": byte_length,
                    }
                    continue

                if pending_audio_header is not None:
                    pending_audio_header = None
                    await websocket.send_json({"type": "error", "code": "MISSING_AUDIO_DATA", "message": "A binary audio frame must follow each audio chunk header."})
                    continue

                if msg_type == "audio":
                    b64_data = payload.get("data", "")
                    seq = payload.get("seq", seq_counter)
                    timestamp_ms = payload.get("timestamp_ms")

                    try:
                        raw_bytes = base64.b64decode(b64_data, validate=True)
                    except Exception:
                        await websocket.send_json({"type": "error", "message": "Invalid base64 payload"})
                        continue

                    if len(raw_bytes) > settings.AUDIO_MAX_CHUNK_BYTES:
                        await websocket.send_json({"type": "error", "message": "Chunk too large"})
                        continue

                    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
                        await websocket.send_json({"type": "error", "code": "INVALID_SEQUENCE", "message": "Audio sequence numbers must be non-negative integers."})
                        continue
                    if timestamp_ms is not None and (
                        not isinstance(timestamp_ms, (int, float)) or isinstance(timestamp_ms, bool)
                        or not math.isfinite(float(timestamp_ms))
                    ):
                        await websocket.send_json({"type": "error", "code": "INVALID_TIMESTAMP", "message": "Audio timestamps must be finite milliseconds."})
                        continue

                    try:
                        await stream.ingest_chunk(raw_data=raw_bytes, sequence_number=seq, timestamp_ms=timestamp_ms)
                    except AudioError as exc:
                        await websocket.send_json({"type": "error", "code": "INVALID_AUDIO", "message": exc.message})
                        continue
                    seq_counter = max(seq_counter, seq + 1)

                    await websocket.send_json({
                        "type": "ack",
                        "seq": seq,
                        "buffered_seconds": stream.buffer.current_duration_seconds,
                    })

                elif msg_type == "control":
                    action = payload.get("action")
                    if action == "pause":
                        await stream.pause()
                    elif action == "resume":
                        await stream.resume()
                    elif action == "stop":
                        await stream.stop()
                    await websocket.send_json({"type": "status", "status": stream.status.value})

                elif msg_type == "ping":
                    await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        logger.info("Audio WebSocket client disconnected", meeting_id=meeting_str)
    except Exception as e:
        logger.error("Error in audio WebSocket handler", error=str(e), meeting_id=meeting_str)
    finally:
        await ws_manager.disconnect(connection_id, close_socket=False)
        logger.info("Exiting audio WebSocket session", meeting_id=meeting_str)


