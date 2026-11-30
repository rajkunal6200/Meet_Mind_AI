"""Authenticated live transcription and structured status channels."""

import asyncio
import json
import uuid

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.audio.manager import get_audio_stream_manager
from app.audio.transcription.events import TranscriptionEvent
from app.core.logging import get_logger
from app.db.session import get_db
from app.websockets.dependencies import authenticate_meeting_websocket
from app.websockets.events import WebSocketEvent
from app.websockets.manager import get_websocket_manager

logger = get_logger(__name__)
websocket_router = APIRouter(prefix="/ws/meetings/{meeting_id}", tags=["Meeting WebSockets"])
MAX_CLIENT_MESSAGE_BYTES = 16 * 1024


class _InvalidClientMessage(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def _read_control_message(websocket: WebSocket) -> str:
    """Accept only bounded ping controls; binary and arbitrary JSON are rejected."""
    message = await websocket.receive()
    if message.get("type") == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    raw = message.get("text")
    if raw is None:
        binary = message.get("bytes") or b""
        raise _InvalidClientMessage("message_too_large" if len(binary) > MAX_CLIENT_MESSAGE_BYTES else "invalid_message")
    if len(raw.encode("utf-8")) > MAX_CLIENT_MESSAGE_BYTES:
        raise _InvalidClientMessage("message_too_large")
    if raw == "ping":
        return raw
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise _InvalidClientMessage("invalid_message") from exc
    if parsed != {"type": "ping"}:
        raise _InvalidClientMessage("invalid_message")
    return raw


async def _send_protocol_error(connection_id: str, meeting_id: str, code: str) -> None:
    manager = get_websocket_manager()
    await manager.send_to_connection(
        connection_id,
        WebSocketEvent(
            type="connection.error", meeting_id=meeting_id,
            payload={"code": code, "message": "Only bounded ping messages are accepted."},
        ),
    )
    await manager.flush_connection(connection_id)


async def _connect(websocket: WebSocket, meeting_id: uuid.UUID, db: AsyncSession, channel: str):
    identity = await authenticate_meeting_websocket(websocket, meeting_id, db)
    if identity is None:
        return None
    user, meeting = identity
    connection_id = await get_websocket_manager().connect(
        websocket, meeting_id=str(meeting.id), user_id=str(user.id), channel=channel
    )
    if connection_id:
        await get_websocket_manager().send_to_connection(
            connection_id,
            WebSocketEvent(
                type="connection.established",
                meeting_id=str(meeting.id),
                payload={"connection_id": connection_id},
            ),
        )
    return connection_id


@websocket_router.websocket("/transcription")
async def transcription_channel(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    connection_id = await _connect(websocket, meeting_id, db, "transcription")
    if not connection_id:
        return

    audio_manager = get_audio_stream_manager()
    meeting_str = str(meeting_id)

    async def forward_transcript(transcript: TranscriptionEvent) -> None:
        if transcript.meeting_id != meeting_str:
            return
        await get_websocket_manager().send_to_connection(
            connection_id,
            WebSocketEvent(
                type="transcription.final" if transcript.is_final else "transcription.interim",
                meeting_id=meeting_str,
                timestamp=transcript.event_timestamp,
                payload={
                    "stream_id": transcript.stream_id,
                    "transcript_text": transcript.transcript_text,
                    "is_final": transcript.is_final,
                    "speaker_id": transcript.speaker_id,
                    "start_timestamp": transcript.start_timestamp,
                    "end_timestamp": transcript.end_timestamp,
                    "confidence": transcript.confidence,
                    "provider": transcript.provider,
                    "words": transcript.words,
                },
            ),
        )

    audio_manager.subscribe_transcription(meeting_str, forward_transcript)
    try:
        while True:
            # Client commands are deliberately limited to a small keepalive shape.
            await _read_control_message(websocket)
    except WebSocketDisconnect:
        pass
    except _InvalidClientMessage as exc:
        await _send_protocol_error(connection_id, meeting_str, exc.code)
    finally:
        audio_manager.unsubscribe_transcription(meeting_str, forward_transcript)
        await get_websocket_manager().disconnect(connection_id, close_socket=True, code=1008)


@websocket_router.websocket("/status")
async def status_channel(
    websocket: WebSocket,
    meeting_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    connection_id = await _connect(websocket, meeting_id, db, "status")
    if not connection_id:
        return
    meeting_str = str(meeting_id)
    audio_manager = get_audio_stream_manager()
    try:
        while True:
            stream = audio_manager.get_stream_for_meeting(meeting_str)
            if stream:
                provider = audio_manager.transcription_manager.get_provider(meeting_str)
                last_error = audio_manager.transcription_manager.get_last_error(meeting_str)
                metrics = stream.get_metrics()
                await get_websocket_manager().send_to_connection(
                    connection_id,
                    WebSocketEvent(
                        type="provider.status",
                        meeting_id=meeting_str,
                        payload={
                            "provider": provider.name if provider else "unavailable",
                            "connected": bool(provider and provider.is_connected),
                            "model": getattr(provider, "model", None),
                            "transcription_state": (
                                "error" if last_error else "ready" if provider and provider.is_connected else "disconnected"
                            ),
                            "error": "Transcription provider encountered an error." if last_error else None,
                            "audio_status": stream.status.value,
                            "stream_id": stream.stream_id,
                            "buffered_chunks": metrics.buffered_chunks,
                            "buffered_seconds": metrics.buffered_duration_seconds,
                            "total_chunks": stream.metadata.total_chunks,
                            "dropped_chunks": metrics.dropped_chunks,
                        },
                    ),
                )
            else:
                await get_websocket_manager().send_to_connection(
                    connection_id,
                    WebSocketEvent(
                        type="provider.status", meeting_id=meeting_str,
                        payload={
                            "provider": None, "connected": False, "model": None,
                            "transcription_state": "inactive", "error": None,
                            "audio_status": "inactive",
                        },
                    ),
                )

            try:
                await asyncio.wait_for(_read_control_message(websocket), timeout=1.5)
            except asyncio.TimeoutError:
                continue
    except _InvalidClientMessage as exc:
        await _send_protocol_error(connection_id, meeting_str, exc.code)
    except WebSocketDisconnect:
        pass
    finally:
        await get_websocket_manager().disconnect(connection_id, close_socket=True, code=1008)
