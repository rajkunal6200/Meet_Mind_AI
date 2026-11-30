"""Session manager for concurrent, meeting isolated transcription providers."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.exceptions import TranscriptionServiceError
from app.audio.transcription.base import TranscriptionEventCallback, TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent
from app.audio.transcription.providers.deepgram import DeepgramTranscriptionProvider
from app.audio.transcription.providers.mock import MockTranscriptionProvider
from app.audio.transcription.providers.whisperlive import WhisperLiveTranscriptionProvider
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

ProviderFactory = Callable[[], TranscriptionProvider]


@dataclass
class _TranscriptionSession:
    metadata: AudioStreamMetadata
    provider: TranscriptionProvider
    callbacks: list[TranscriptionEventCallback] = field(default_factory=list)
    receive_task: asyncio.Task[None] | None = None
    close_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    connected: bool = False
    closing: bool = False
    closed: bool = False
    last_error: Exception | None = None


class TranscriptionManager:
    """Own provider lifecycle and route audio/events by meeting and stream ID."""

    def __init__(
        self,
        provider_factories: dict[str, ProviderFactory] | None = None,
    ) -> None:
        self._uses_default_factories = provider_factories is None
        self._provider_factories = provider_factories or {
            "local": WhisperLiveTranscriptionProvider,
            "deepgram": DeepgramTranscriptionProvider,
            "mock": MockTranscriptionProvider,
        }
        self._sessions: dict[str, _TranscriptionSession] = {}
        self._lock = asyncio.Lock()

    async def connect(
        self,
        metadata: AudioStreamMetadata,
        provider_name: str | None = None,
        on_event: TranscriptionEventCallback | None = None,
        language_preference: str | None = None,
    ) -> TranscriptionProvider:
        """Connect one provider session and start its asynchronous event reader.

        The configured provider is used by default. Provider initialization failures
        are raised so callers can report them; local transcription never falls back
        to mock or a paid network provider.
        """
        selected_name = (provider_name or settings.TRANSCRIPTION_PROVIDER).strip().lower()
        # Preserve the legacy Deepgram no-key development behavior. Local provider
        # failures never enter this branch and are always raised to the caller.
        if (
            selected_name == "deepgram"
            and self._uses_default_factories
            and not settings.DEEPGRAM_API_KEY
        ):
            logger.info(
                "Deepgram credentials are absent; using the configured legacy mock fallback",
                meeting_id=metadata.meeting_id,
            )
            selected_name = "mock"

        factory = self._provider_factories.get(selected_name)
        if factory is None:
            raise ValueError(f"Unsupported transcription provider: {provider_name}")

        provider = factory()
        if selected_name == "local" and language_preference is not None and isinstance(provider, WhisperLiveTranscriptionProvider):
            provider.language = language_preference
        session = _TranscriptionSession(metadata=metadata, provider=provider)
        if on_event is not None:
            session.callbacks.append(on_event)

        async with self._lock:
            existing = self._sessions.get(metadata.meeting_id)
            if existing and not existing.closed:
                if existing.metadata.stream_id == metadata.stream_id:
                    if on_event is not None and on_event not in existing.callbacks:
                        existing.callbacks.append(on_event)
                    return existing.provider
                raise TranscriptionServiceError(
                    "A transcription session is already active for this meeting.",
                    stream_id=metadata.stream_id,
                )
            self._sessions[metadata.meeting_id] = session

        try:
            await provider.connect(metadata)
        except asyncio.CancelledError:
            await self._remove_failed_session(session)
            raise
        except Exception:
            await self._remove_failed_session(session)
            raise

        async with self._lock:
            if self._sessions.get(metadata.meeting_id) is not session or session.closing:
                should_close = True
            else:
                session.connected = True
                session.receive_task = asyncio.create_task(
                    self._receive_events(session),
                    name=f"transcription_rx_{metadata.meeting_id}_{metadata.stream_id}",
                )
                should_close = False

        if should_close:
            await provider.close()
            raise TranscriptionServiceError(
                "Transcription session closed while connecting.",
                stream_id=metadata.stream_id,
            )
        return provider

    async def _remove_failed_session(self, session: _TranscriptionSession) -> None:
        try:
            await session.provider.close()
        except Exception:
            pass
        async with self._lock:
            if self._sessions.get(session.metadata.meeting_id) is session:
                self._sessions.pop(session.metadata.meeting_id, None)
            session.closed = True

    async def send_audio(self, meeting_id: str, chunk: AudioChunk) -> None:
        """Route a chunk only to the provider session that owns its stream."""
        async with self._lock:
            session = self._sessions.get(meeting_id)
            if session is None or not session.connected or session.closing:
                raise TranscriptionServiceError(
                    "No active transcription session for this meeting.",
                    stream_id=chunk.stream_id,
                )
            if chunk.stream_id != session.metadata.stream_id:
                raise TranscriptionServiceError(
                    "Audio chunk does not belong to this meeting's transcription stream.",
                    stream_id=chunk.stream_id,
                )
            provider = session.provider

        try:
            await provider.send_audio(chunk)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            session.last_error = exc
            logger.error(
                "Transcription provider audio send failed",
                meeting_id=meeting_id,
                stream_id=chunk.stream_id,
                provider=provider.name,
                error=str(exc),
            )
            raise

    async def _receive_events(self, session: _TranscriptionSession) -> None:
        try:
            async for event in session.provider.receive_transcription_events():
                if (
                    event.meeting_id != session.metadata.meeting_id
                    or event.stream_id != session.metadata.stream_id
                ):
                    logger.error(
                        "Dropped transcription event with mismatched session identifiers",
                        expected_meeting_id=session.metadata.meeting_id,
                        expected_stream_id=session.metadata.stream_id,
                        event_meeting_id=event.meeting_id,
                        event_stream_id=event.stream_id,
                    )
                    continue
                for callback in tuple(session.callbacks):
                    try:
                        await callback(event)
                    except asyncio.CancelledError:
                        raise
                    except Exception as exc:
                        logger.error(
                            "Transcription event callback failed",
                            meeting_id=session.metadata.meeting_id,
                            error=str(exc),
                        )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            session.last_error = exc
            logger.error(
                "Transcription provider event stream failed",
                meeting_id=session.metadata.meeting_id,
                stream_id=session.metadata.stream_id,
                provider=session.provider.name,
                error=str(exc),
            )

    async def close(self, meeting_id: str) -> None:
        """Flush provider output, stop its reader, and remove the meeting session."""
        async with self._lock:
            session = self._sessions.get(meeting_id)
        if session is None:
            return

        async with session.close_lock:
            if session.closed:
                return
            session.closing = True
            try:
                await session.provider.close()
            except Exception as exc:
                logger.warning(
                    "Transcription provider close failed",
                    meeting_id=meeting_id,
                    provider=session.provider.name,
                    error=str(exc),
                )

            task = session.receive_task
            if task is not None and not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), timeout=5.0)
                except asyncio.TimeoutError:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
            elif task is not None:
                await asyncio.gather(task, return_exceptions=True)

            async with self._lock:
                if self._sessions.get(meeting_id) is session:
                    self._sessions.pop(meeting_id, None)
                session.connected = False
                session.closed = True

    async def close_all(self) -> None:
        """Close all active meeting sessions during application shutdown."""
        async with self._lock:
            meeting_ids = tuple(self._sessions)
        await asyncio.gather(*(self.close(meeting_id) for meeting_id in meeting_ids))

    def subscribe(self, meeting_id: str, callback: TranscriptionEventCallback) -> None:
        """Register a listener for one active meeting session."""
        session = self._sessions.get(meeting_id)
        if session is not None and callback not in session.callbacks:
            session.callbacks.append(callback)

    def unsubscribe(self, meeting_id: str, callback: TranscriptionEventCallback) -> None:
        """Remove a listener from one active meeting session."""
        session = self._sessions.get(meeting_id)
        if session is not None and callback in session.callbacks:
            session.callbacks.remove(callback)

    def get_provider(self, meeting_id: str) -> TranscriptionProvider | None:
        """Return the provider attached to a meeting, if one is active."""
        session = self._sessions.get(meeting_id)
        return session.provider if session and not session.closed else None

    def get_last_error(self, meeting_id: str) -> Exception | None:
        """Return the last asynchronous receive error for a meeting session."""
        session = self._sessions.get(meeting_id)
        return session.last_error if session else None

    @property
    def active_meeting_ids(self) -> tuple[str, ...]:
        return tuple(meeting_id for meeting_id, session in self._sessions.items() if not session.closed)
