"""
AudioStreamManager: coordinates active audio streams, routing, transcription sinks,
and WebSocket event subscriptions.
"""

import asyncio
import uuid

from app.audio.base import (
    AudioChunk,
    AudioProvider,
    AudioSink,
    StreamStatus,
)
from app.audio.formats import AudioFormatSpec
from app.audio.stream import AudioStream
from app.audio.transcription.base import TranscriptionEventCallback
from app.audio.transcription.events import TranscriptionEvent
from app.audio.transcription.manager import TranscriptionManager
from app.services.transcript_memory import save_final
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class _TranscriptionAudioSink(AudioSink):
    """Adapts AudioStream sink delivery to a meeting scoped transcription session."""

    def __init__(self, manager: TranscriptionManager, meeting_id: str) -> None:
        self._manager = manager
        self._meeting_id = meeting_id
        self._closed = False

    async def write_chunk(self, chunk: AudioChunk) -> None:
        if not self._closed:
            await self._manager.send_audio(self._meeting_id, chunk)

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            await self._manager.close(self._meeting_id)


class AudioStreamManager:
    """
    Central manager for concurrent real-time audio streams across all meetings.
    - Coordinates AudioStream instantiation and cleanup
    - Configures transcription engine (local WhisperLive, Deepgram, or Mock)
    - Distributes transcription events to WebSocket clients
    """

    def __init__(self, persist: TranscriptionEventCallback | None = None):
        self._persist = persist
        # meeting_id -> AudioStream
        self._streams_by_meeting: dict[str, AudioStream] = {}
        # stream_id -> AudioStream
        self._streams_by_id: dict[str, AudioStream] = {}
        # meeting_id -> list of subscriber callbacks
        self._transcription_subscribers: dict[str, list[TranscriptionEventCallback]] = {}
        self.transcription_manager = TranscriptionManager()
        # Input providers and their producer tasks are tracked independently from STT.
        self._audio_providers: dict[str, AudioProvider] = {}
        self._audio_provider_tasks: dict[str, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()

    async def get_or_create_stream(
        self,
        meeting_id: str,
        user_id: str,
        provider_preference: str | None = None,
        target_spec: AudioFormatSpec | None = None,
        language_preference: str | None = None,
    ) -> AudioStream:
        """
        Retrieve the active AudioStream for a meeting or initialize a new stream
        with an attached transcription sink.
        """
        async with self._lock:
            existing = self._streams_by_meeting.get(meeting_id)
            if existing and existing.is_active():
                return existing

            if target_spec is None:
                sample_rate = (
                    settings.DEEPGRAM_SAMPLE_RATE
                    if (provider_preference or settings.TRANSCRIPTION_PROVIDER).lower() == "deepgram"
                    else settings.AUDIO_SAMPLE_RATE
                )
                target_spec = AudioFormatSpec(
                    sample_rate=sample_rate,
                    channels=settings.AUDIO_CHANNELS,
                    bit_depth=16,
                )

            stream_id = str(uuid.uuid4())
            stream = AudioStream(
                stream_id=stream_id,
                meeting_id=meeting_id,
                user_id=user_id,
                target_spec=target_spec,
            )

            selected_provider = provider_preference or settings.TRANSCRIPTION_PROVIDER
            try:
                await self.transcription_manager.connect(
                    stream.metadata,
                    provider_name=selected_provider,
                    on_event=lambda event: self._broadcast_transcription(meeting_id, event),
                    language_preference=language_preference,
                )
                await stream.add_sink(_TranscriptionAudioSink(self.transcription_manager, meeting_id))
                await stream.start()
            except Exception:
                await self.transcription_manager.close(meeting_id)
                await stream.stop()
                await self.publish_event(
                    "audio.stream.error", meeting_id,
                    {"stream_id": stream_id, "message": "Audio or transcription provider could not connect."},
                )
                raise

            self._streams_by_meeting[meeting_id] = stream
            self._streams_by_id[stream_id] = stream
            logger.info(
                "Initialized audio stream",
                stream_id=stream_id,
                meeting_id=meeting_id,
                stt_provider=(
                    self.transcription_manager.get_provider(meeting_id).name
                    if self.transcription_manager.get_provider(meeting_id)
                    else "unavailable"
                ),
            )
            await self.publish_event(
                "audio.stream.started",
                meeting_id,
                {"stream_id": stream.stream_id, "status": stream.status.value,
                 "sample_rate": stream.target_spec.sample_rate},
            )
            return stream

    async def start_stream(
        self,
        meeting_id: str,
        user_id: str,
        audio_provider: AudioProvider,
        provider_preference: str | None = None,
        target_spec: AudioFormatSpec | None = None,
        language_preference: str | None = None,
    ) -> AudioStream:
        """Start an input provider and route its chunks into the meeting stream."""
        stream = await self.get_or_create_stream(
            meeting_id=meeting_id,
            user_id=user_id,
            provider_preference=provider_preference,
            target_spec=target_spec,
            language_preference=language_preference,
        )

        async with self._lock:
            current_provider = self._audio_providers.get(meeting_id)
            current_task = self._audio_provider_tasks.get(meeting_id)
            if current_task is not None and not current_task.done():
                if current_provider is audio_provider:
                    return stream
                raise RuntimeError(f"An audio provider is already running for meeting {meeting_id}")

            try:
                await audio_provider.start()
            except Exception:
                await self.publish_event(
                    "audio.stream.error", meeting_id,
                    {"stream_id": stream.stream_id, "message": "Audio input provider could not start."},
                )
                raise
            task = asyncio.create_task(
                self._consume_provider(stream, audio_provider),
                name=f"audio_provider_{stream.stream_id}",
            )
            self._audio_providers[meeting_id] = audio_provider
            self._audio_provider_tasks[meeting_id] = task

        logger.info(
            "Started audio input provider",
            meeting_id=meeting_id,
            stream_id=stream.stream_id,
            audio_provider=type(audio_provider).__name__,
        )
        return stream

    async def _consume_provider(self, stream: AudioStream, provider: AudioProvider) -> None:
        """Validate and enqueue chunks produced by an input provider."""
        try:
            async for chunk in provider.stream_chunks():
                if not stream.is_active():
                    break
                # AudioStream owns the canonical stream ID and applies it when it
                # builds its internal AudioChunk from this provider's raw payload.
                await stream.ingest_chunk(
                    raw_data=chunk.data,
                    sequence_number=chunk.sequence_number,
                    timestamp_ms=chunk.timestamp_ms,
                    source_spec=chunk.format_spec,
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stream.metadata.status = StreamStatus.ERROR
            logger.error(
                "Audio input provider failed",
                meeting_id=stream.meeting_id,
                stream_id=stream.stream_id,
                error=str(exc),
            )
            await self.publish_event(
                "audio.stream.error", stream.meeting_id,
                {"stream_id": stream.stream_id, "message": "Audio capture provider failed."},
            )

    def get_stream_for_meeting(self, meeting_id: str) -> AudioStream | None:
        """Fetch active stream by meeting ID."""
        return self._streams_by_meeting.get(meeting_id)

    def get_stream_by_id(self, stream_id: str) -> AudioStream | None:
        """Fetch stream by stream ID."""
        return self._streams_by_id.get(stream_id)

    async def stop_stream_for_meeting(self, meeting_id: str) -> AudioStream | None:
        """Gracefully stop and remove the active audio stream for a meeting."""
        async with self._lock:
            stream = self._streams_by_meeting.pop(meeting_id, None)
            audio_provider = self._audio_providers.pop(meeting_id, None)
            audio_task = self._audio_provider_tasks.pop(meeting_id, None)

            if audio_provider:
                try:
                    await audio_provider.stop()
                except Exception as exc:
                    logger.error(
                        "Failed to stop audio input provider",
                        meeting_id=meeting_id,
                        error=str(exc),
                    )

            if audio_task and not audio_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(audio_task), timeout=2.0)
                except asyncio.TimeoutError:
                    audio_task.cancel()
                    await asyncio.gather(audio_task, return_exceptions=True)
                except Exception as exc:
                    logger.error(
                        "Audio input provider task ended with an error",
                        meeting_id=meeting_id,
                        error=str(exc),
                    )

            if stream:
                self._streams_by_id.pop(stream.stream_id, None)
                await stream.stop()
            else:
                await self.transcription_manager.close(meeting_id)

            logger.info("Stopped audio stream for meeting", meeting_id=meeting_id)
            await self.publish_event(
                "audio.stream.stopped", meeting_id,
                {"stream_id": stream.stream_id if stream else None, "status": "stopped"},
            )
            return stream

    @staticmethod
    async def publish_event(event_type: str, meeting_id: str, payload: dict) -> None:
        """Queue lifecycle events without coupling audio to a socket connection."""
        try:
            from app.websockets.events import WebSocketEvent
            from app.websockets.manager import get_websocket_manager

            await get_websocket_manager().publish(
                WebSocketEvent(type=event_type, meeting_id=str(meeting_id), payload=payload)
            )
        except Exception as exc:
            logger.debug("Could not publish audio lifecycle event", meeting_id=meeting_id, error=str(exc))

    def subscribe_transcription(self, meeting_id: str, callback: TranscriptionEventCallback) -> None:
        """Register a WebSocket listener for real-time transcription events."""
        if meeting_id not in self._transcription_subscribers:
            self._transcription_subscribers[meeting_id] = []
        self._transcription_subscribers[meeting_id].append(callback)

    def unsubscribe_transcription(self, meeting_id: str, callback: TranscriptionEventCallback) -> None:
        """Unregister a WebSocket listener."""
        if meeting_id in self._transcription_subscribers:
            if callback in self._transcription_subscribers[meeting_id]:
                self._transcription_subscribers[meeting_id].remove(callback)
            if not self._transcription_subscribers[meeting_id]:
                del self._transcription_subscribers[meeting_id]

    async def _broadcast_transcription(self, meeting_id: str, event: TranscriptionEvent) -> None:
        """Forward incoming transcription events to all registered subscribers."""
        if self._persist is not None:
            await self._persist(event)
        subscribers = list(self._transcription_subscribers.get(meeting_id, []))
        if not subscribers:
            return

        await asyncio.gather(
            *(cb(event) for cb in subscribers),
            return_exceptions=True,
        )

    async def stop_all(self) -> None:
        """Stop all active streams during application shutdown."""
        meeting_ids = list(self._streams_by_meeting.keys())
        for m_id in meeting_ids:
            await self.stop_stream_for_meeting(m_id)
        await self.transcription_manager.close_all()


# Global singleton instance
_audio_stream_manager: AudioStreamManager | None = None


def get_audio_stream_manager() -> AudioStreamManager:
    """Return the global AudioStreamManager singleton."""
    global _audio_stream_manager
    if _audio_stream_manager is None:
        _audio_stream_manager = AudioStreamManager(persist=save_final)
    return _audio_stream_manager
