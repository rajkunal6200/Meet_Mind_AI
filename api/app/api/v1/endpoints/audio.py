"""
Audio streaming REST management endpoints:
- POST /api/v1/meetings/{meeting_id}/audio/start
- POST /api/v1/meetings/{meeting_id}/audio/stop
- GET  /api/v1/meetings/{meeting_id}/audio/status
"""

import asyncio
import re
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.audio.formats import STANDARD_AUDIO_SPEC, AudioFormatSpec
from app.audio.manager import get_audio_stream_manager
from app.audio.providers.mock_audio import MockAudioSource
from app.core.config import settings
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.audio_stream import AudioStream as AudioStreamModel
from app.models.meeting import Meeting
from app.models.user import User
from app.schemas.audio import (
    AudioMetricsSchema,
    AudioStatusResponse,
    AudioStreamResponse,
    StartAudioStreamRequest,
)

logger = get_logger(__name__)

router = APIRouter(prefix="/meetings/{meeting_id}/audio", tags=["Audio Streaming"])

# Tracks active mock generator tasks: meeting_id -> asyncio.Task
_active_mock_tasks: dict[str, asyncio.Task] = {}


async def _verify_meeting_ownership(
    db: AsyncSession, meeting_id: uuid.UUID, user_id: uuid.UUID
) -> Meeting:
    """Validate that the meeting exists and belongs to the authenticated user."""
    stmt = select(Meeting).where(Meeting.id == meeting_id)
    result = await db.execute(stmt)
    meeting = result.scalar_one_or_none()

    if not meeting:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Meeting not found.",
        )

    if meeting.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this meeting's audio stream.",
        )

    return meeting


@router.post(
    "/start",
    response_model=AudioStreamResponse,
    status_code=status.HTTP_200_OK,
    summary="Start audio stream capture for meeting",
)
async def start_audio_stream(
    meeting_id: uuid.UUID,
    body: StartAudioStreamRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AudioStreamResponse:
    """
    Initializes a real-time audio stream pipeline for the meeting.
    If meeting platform is 'mock', automatically begins streaming synthetic speech audio.
    """
    meeting = await _verify_meeting_ownership(db, meeting_id, current_user.id)
    language = (body.language or "").strip()
    if language and language.lower() != "auto" and not re.fullmatch(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})*", language):
        raise HTTPException(status_code=422, detail="Language must be a valid language code or auto.")
    manager = get_audio_stream_manager()
    meeting_str = str(meeting_id)

    default_sample_rate = settings.DEEPGRAM_SAMPLE_RATE if body.provider == "deepgram" else settings.AUDIO_SAMPLE_RATE
    target_spec = AudioFormatSpec(
        sample_rate=(
            body.sample_rate if body.sample_rate is not None else default_sample_rate
        ),
        channels=body.channels if body.channels is not None else settings.AUDIO_CHANNELS,
        bit_depth=16,
    )

    stream = await manager.get_or_create_stream(
        meeting_id=meeting_str,
        user_id=str(current_user.id),
        provider_preference=body.provider,
        target_spec=target_spec,
        language_preference=(language if language else None),
    )

    # If mock platform, start simulated audio generator task
    if meeting.platform.lower() == "mock" and meeting_str not in _active_mock_tasks:
        mock_source = MockAudioSource(stream_id=stream.stream_id, chunk_duration_ms=100)

        async def _run_mock_audio():
            try:
                async for chunk in mock_source.stream_chunks():
                    if not stream.is_active():
                        break
                    await stream.ingest_chunk(
                        raw_data=chunk.data,
                        sequence_number=chunk.sequence_number,
                        timestamp_ms=chunk.timestamp_ms,
                        source_spec=chunk.format_spec,
                    )
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.error("Error in mock audio streaming task", error=str(e), meeting_id=meeting_str)
                await manager.publish_event(
                    "audio.stream.error", meeting_str,
                    {"stream_id": stream.stream_id, "message": "Mock audio source failed."},
                )

        task = asyncio.create_task(_run_mock_audio(), name=f"mock_audio_{meeting_str}")
        _active_mock_tasks[meeting_str] = task

    metrics = stream.get_metrics()
    return AudioStreamResponse(
        stream_id=stream.stream_id,
        meeting_id=meeting_str,
        status=stream.status.value,
        sample_rate=stream.target_spec.sample_rate,
        channels=stream.target_spec.channels,
        total_chunks=stream.metadata.total_chunks,
        total_bytes=stream.metadata.total_bytes,
        duration_seconds=stream.metadata.duration_seconds,
        metrics=AudioMetricsSchema(
            buffered_chunks=metrics.buffered_chunks,
            buffered_bytes=metrics.buffered_bytes,
            buffered_duration_seconds=metrics.buffered_duration_seconds,
            dropped_chunks=metrics.dropped_chunks,
            out_of_order_count=metrics.out_of_order_count,
            duplicate_chunks_count=metrics.duplicate_chunks_count,
            total_chunks_processed=metrics.total_chunks_processed,
        ),
    )


@router.post(
    "/stop",
    response_model=AudioStreamResponse,
    status_code=status.HTTP_200_OK,
    summary="Stop audio stream capture for meeting",
)
async def stop_audio_stream(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AudioStreamResponse:
    """Gracefully terminates audio ingestion, flushes pending buffers, and shuts down STT."""
    await _verify_meeting_ownership(db, meeting_id, current_user.id)
    manager = get_audio_stream_manager()
    meeting_str = str(meeting_id)

    # Cancel mock generator task if running
    mock_task = _active_mock_tasks.pop(meeting_str, None)
    if mock_task and not mock_task.done():
        mock_task.cancel()

    stream = await manager.stop_stream_for_meeting(meeting_str)

    if not stream:
        return AudioStreamResponse(
            stream_id="none",
            meeting_id=meeting_str,
            status="stopped",
        )

    metrics = stream.get_metrics()
    return AudioStreamResponse(
        stream_id=stream.stream_id,
        meeting_id=meeting_str,
        status="stopped",
        sample_rate=stream.target_spec.sample_rate,
        channels=stream.target_spec.channels,
        total_chunks=stream.metadata.total_chunks,
        total_bytes=stream.metadata.total_bytes,
        duration_seconds=stream.metadata.duration_seconds,
        metrics=AudioMetricsSchema(
            buffered_chunks=metrics.buffered_chunks,
            buffered_bytes=metrics.buffered_bytes,
            buffered_duration_seconds=metrics.buffered_duration_seconds,
            dropped_chunks=metrics.dropped_chunks,
            out_of_order_count=metrics.out_of_order_count,
            duplicate_chunks_count=metrics.duplicate_chunks_count,
            total_chunks_processed=metrics.total_chunks_processed,
        ),
    )


@router.get(
    "/status",
    response_model=AudioStatusResponse,
    summary="Get current audio streaming metrics and status",
)
async def get_audio_stream_status(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AudioStatusResponse:
    """Query live audio buffer metrics, chunk count, and ingestion health."""
    meeting = await _verify_meeting_ownership(db, meeting_id, current_user.id)
    manager = get_audio_stream_manager()
    meeting_str = str(meeting_id)

    stream = manager.get_stream_for_meeting(meeting_str)
    if not stream:
        return AudioStatusResponse(
            meeting_id=meeting_str,
            is_streaming=False,
            status="inactive",
        )

    metrics = stream.get_metrics()
    return AudioStatusResponse(
        meeting_id=meeting_str,
        is_streaming=stream.is_active(),
        stream_id=stream.stream_id,
        status=stream.status.value,
        provider=(
            manager.transcription_manager.get_provider(meeting_str).name
            if manager.transcription_manager.get_provider(meeting_str)
            else None
        ),
        metrics=AudioMetricsSchema(
            buffered_chunks=metrics.buffered_chunks,
            buffered_bytes=metrics.buffered_bytes,
            buffered_duration_seconds=metrics.buffered_duration_seconds,
            dropped_chunks=metrics.dropped_chunks,
            out_of_order_count=metrics.out_of_order_count,
            duplicate_chunks_count=metrics.duplicate_chunks_count,
            total_chunks_processed=metrics.total_chunks_processed,
        ),
    )
