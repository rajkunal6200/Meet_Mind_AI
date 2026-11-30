"""Async adapter for a locally hosted Collabora WhisperLive server."""

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator
from datetime import datetime, timezone
import json
import math
import uuid
from typing import Any

import websockets

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.exceptions import TranscriptionServiceError
from app.audio.formats import AudioFormat, validate_pcm16_chunk
from app.audio.transcription.base import TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent
from app.core.config import settings

END_OF_AUDIO = b"END_OF_AUDIO"
MAX_FINAL_SEGMENT_KEYS = 4096


class WhisperLiveTranscriptionProvider(TranscriptionProvider):
    """Stream validated PCM16 chunks to a local WhisperLive faster-whisper server.

    WhisperLive owns model loading and inference in its local server process. This
    adapter speaks its streaming protocol while keeping browser audio on the
    existing authenticated MeetMind WebSocket and AudioStreamManager pipeline.
    """

    def __init__(self, language: str | None = None) -> None:
        self.language = language
        self._metadata: AudioStreamMetadata | None = None
        self._socket: Any | None = None
        self._uid: str | None = None
        self._connected = False
        self._closing = False
        self._send_lock = asyncio.Lock()
        self._final_segments: OrderedDict[tuple[float, float, str], None] = OrderedDict()
        self._last_partial: tuple[float, float, str] | None = None
        self._audio_elapsed = 0.0

    @property
    def name(self) -> str:
        return "whisperlive"

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def model(self) -> str:
        return settings.LOCAL_STT_MODEL

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        if not settings.LOCAL_STT_ENABLED:
            raise TranscriptionServiceError(
                "Local transcription is disabled. Set LOCAL_STT_ENABLED=true to enable it.",
                stream_id=metadata.stream_id,
            )
        if settings.LOCAL_STT_ENGINE != "whisperlive":
            raise TranscriptionServiceError(
                f"Unsupported local transcription engine: {settings.LOCAL_STT_ENGINE}.",
                stream_id=metadata.stream_id,
            )
        if self._connected:
            if self._metadata and self._metadata.stream_id == metadata.stream_id:
                return
            raise TranscriptionServiceError(
                "WhisperLive provider is already connected to another stream.",
                stream_id=metadata.stream_id,
            )
        spec = metadata.format_spec
        if spec.format != AudioFormat.PCM16 or spec.bit_depth != 16 or spec.sample_rate != 16000 or spec.channels != 1:
            raise TranscriptionServiceError(
                "WhisperLive requires mono 16 kHz PCM16 audio.",
                stream_id=metadata.stream_id,
            )

        self._metadata = metadata
        self._uid = str(uuid.uuid4())
        self._closing = False
        self._audio_elapsed = 0.0
        self._final_segments.clear()
        self._last_partial = None

        try:
            self._socket = await websockets.connect(
                settings.LOCAL_STT_SERVER_URL,
                open_timeout=settings.LOCAL_STT_CONNECT_TIMEOUT_SECONDS,
                close_timeout=2,
                ping_interval=20,
                ping_timeout=20,
                max_size=1_048_576,
                compression=None,
            )
            requested_language = None if self.language == "auto" else (
                self.language if self.language is not None else settings.LOCAL_STT_LANGUAGE
            )
            if requested_language:
                requested_language = requested_language.split("-", maxsplit=1)[0].split("_", maxsplit=1)[0]
            await self._socket.send(json.dumps({
                "uid": self._uid,
                "language": requested_language,
                "task": "transcribe",
                "model": settings.LOCAL_STT_MODEL,
                "use_vad": settings.LOCAL_STT_VAD_ENABLED,
                "audio_format": "int16",
                # The frontend needs only the current and previous segment; the
                # adapter deduplicates confirmed segments by their timestamps.
                "send_last_n_segments": 2,
                "same_output_threshold": settings.LOCAL_STT_SAME_OUTPUT_THRESHOLD,
                "enable_diarization": settings.LOCAL_STT_DIARIZATION_ENABLED,
                "word_timestamps": settings.LOCAL_STT_WORD_TIMESTAMPS,
            }))
            await self._wait_until_ready()
            self._connected = True
        except TranscriptionServiceError:
            await self._close_socket()
            raise
        except asyncio.CancelledError:
            await self._close_socket()
            raise
        except Exception as exc:
            await self._close_socket()
            raise TranscriptionServiceError(
                "Could not connect to the local WhisperLive server. Start the configured local transcription engine and try again.",
                stream_id=metadata.stream_id,
                details={"server_url": settings.LOCAL_STT_SERVER_URL},
            ) from exc

    async def _wait_until_ready(self) -> None:
        if self._socket is None or self._uid is None:
            raise TranscriptionServiceError("WhisperLive connection was not initialized.")
        deadline = asyncio.get_running_loop().time() + settings.LOCAL_STT_READY_TIMEOUT_SECONDS
        while True:
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                raise TranscriptionServiceError(
                    "Timed out while WhisperLive loaded the local speech model.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                )
            try:
                raw = await asyncio.wait_for(self._socket.recv(), timeout=remaining)
            except asyncio.TimeoutError as exc:
                raise TranscriptionServiceError(
                    "Timed out while WhisperLive loaded the local speech model.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                ) from exc
            message = self._decode_message(raw)
            if message is None or message.get("uid") != self._uid:
                continue
            status_value = message.get("status")
            if status_value == "ERROR":
                error = str(message.get("message") or "WhisperLive failed to initialize the model.")
                raise TranscriptionServiceError(
                    f"Local WhisperLive initialization failed: {error}",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                )
            if status_value == "WAIT":
                raise TranscriptionServiceError(
                    "The local WhisperLive server has reached its client limit.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                )
            if message.get("message") == "SERVER_READY":
                return
            if message.get("message") == "DISCONNECT":
                raise TranscriptionServiceError(
                    "WhisperLive closed the session before the local model became ready.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                )

    @staticmethod
    def _decode_message(raw: str | bytes) -> dict[str, Any] | None:
        if isinstance(raw, bytes):
            return None
        try:
            message = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
        return message if isinstance(message, dict) else None

    async def send_audio(self, chunk: AudioChunk) -> None:
        if not self._connected or self._socket is None or self._closing:
            raise TranscriptionServiceError(
                "Local WhisperLive provider is not connected.", stream_id=chunk.stream_id
            )
        if self._metadata is None or chunk.stream_id != self._metadata.stream_id:
            raise TranscriptionServiceError(
                "Audio chunk does not belong to this WhisperLive stream.", stream_id=chunk.stream_id
            )
        try:
            validate_pcm16_chunk(chunk.data, chunk.format_spec)
        except Exception as exc:
            raise TranscriptionServiceError(
                "WhisperLive only accepts valid PCM16 audio chunks.", stream_id=chunk.stream_id
            ) from exc
        if chunk.format_spec.sample_rate != 16000 or chunk.format_spec.channels != 1:
            raise TranscriptionServiceError(
                "Audio format does not match the active WhisperLive session.", stream_id=chunk.stream_id
            )
        try:
            async with self._send_lock:
                if self._closing or self._socket is None:
                    raise TranscriptionServiceError(
                        "WhisperLive provider is closing.", stream_id=chunk.stream_id
                    )
                if chunk.sequence_number % 10 == 0:
                    print("MIC_PEAK", max(abs(v) for v in memoryview(chunk.data).cast("h")), flush=True)
                await self._socket.send(chunk.data)
            self._audio_elapsed += chunk.duration_ms / 1000.0
        except asyncio.CancelledError:
            raise
        except TranscriptionServiceError:
            raise
        except Exception as exc:
            self._connected = False
            raise TranscriptionServiceError(
                "Failed to send audio to the local WhisperLive server.", stream_id=chunk.stream_id
            ) from exc

    def receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        return self._receive_transcription_events()

    async def _receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        socket = self._socket
        if socket is None:
            raise TranscriptionServiceError("Local WhisperLive provider is not connected.")
        try:
            async for raw in socket:
                message = self._decode_message(raw)
                if message is None or message.get("uid") != self._uid:
                    continue
                status_value = message.get("status")
                if status_value == "ERROR":
                    raise TranscriptionServiceError(
                        f"Local WhisperLive transcription failed: {message.get('message') or 'model error'}",
                        stream_id=self._metadata.stream_id if self._metadata else None,
                    )
                if status_value == "WAIT":
                    raise TranscriptionServiceError(
                        "The local WhisperLive server has reached its client limit.",
                        stream_id=self._metadata.stream_id if self._metadata else None,
                    )
                if message.get("message") == "DISCONNECT":
                    break
                for event in self._events_from_message(message):
                    yield event
        except asyncio.CancelledError:
            raise
        except TranscriptionServiceError:
            raise
        except Exception as exc:
            if not self._closing:
                raise TranscriptionServiceError(
                    "The local WhisperLive connection ended unexpectedly.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                ) from exc
        if not self._closing:
            self._connected = False
            raise TranscriptionServiceError(
                "The local WhisperLive server disconnected during transcription.",
                stream_id=self._metadata.stream_id if self._metadata else None,
            )

    def _events_from_message(self, message: dict[str, Any]) -> list[TranscriptionEvent]:
        metadata = self._metadata
        segments = message.get("segments")
        if metadata is None or not isinstance(segments, list):
            return []

        events: list[TranscriptionEvent] = []
        incomplete: tuple[dict[str, Any], float, float, str] | None = None
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            text = str(segment.get("text") or "").strip()
            if not text:
                continue
            start = self._segment_time(segment.get("start"), self._audio_elapsed)
            end = self._segment_time(segment.get("end"), max(start, self._audio_elapsed))
            if end < start:
                end = start
            key = (round(start, 3), round(end, 3), text)
            is_final = segment.get("completed") is True
            if is_final:
                if key in self._final_segments:
                    continue
                self._final_segments[key] = None
                self._final_segments.move_to_end(key)
                while len(self._final_segments) > MAX_FINAL_SEGMENT_KEYS:
                    self._final_segments.popitem(last=False)
                self._last_partial = None
                words = segment.get("words")
                events.append(TranscriptionEvent(
                    meeting_id=metadata.meeting_id,
                    stream_id=metadata.stream_id,
                    transcript_text=text,
                    is_final=True,
                    speaker_id=self._speaker(segment.get("speaker")),
                    start_timestamp=start,
                    end_timestamp=end,
                    confidence=self._confidence(segment.get("confidence")),
                    provider=self.name,
                    event_timestamp=datetime.now(timezone.utc),
                    words=[word for word in words if isinstance(word, dict)] if isinstance(words, list) else [],
                ))
            else:
                incomplete = (segment, start, end, text)

        if incomplete is not None:
            segment, start, end, text = incomplete
            key = (round(start, 3), round(end, 3), text)
            if key != self._last_partial:
                self._last_partial = key
                words = segment.get("words")
                events.append(TranscriptionEvent(
                    meeting_id=metadata.meeting_id,
                    stream_id=metadata.stream_id,
                    transcript_text=text,
                    is_final=False,
                    speaker_id=self._speaker(segment.get("speaker")),
                    start_timestamp=start,
                    end_timestamp=end,
                    confidence=self._confidence(segment.get("confidence")),
                    provider=self.name,
                    event_timestamp=datetime.now(timezone.utc),
                    words=[word for word in words if isinstance(word, dict)] if isinstance(words, list) else [],
                ))
        return events

    def _segment_time(self, value: Any, fallback: float) -> float:
        try:
            result = float(value)
        except (TypeError, ValueError):
            return max(0.0, fallback)
        return result if math.isfinite(result) and result >= 0 else max(0.0, fallback)

    @staticmethod
    def _speaker(value: Any) -> str | int | None:
        return value if isinstance(value, (str, int)) and not isinstance(value, bool) else None

    @staticmethod
    def _confidence(value: Any) -> float | None:
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            return None
        return confidence if math.isfinite(confidence) and 0.0 <= confidence <= 1.0 else None

    async def close(self) -> None:
        self._closing = True
        socket = self._socket
        if socket is None:
            self._connected = False
            return
        if self._connected:
            try:
                async with self._send_lock:
                    await socket.send(END_OF_AUDIO)
                await asyncio.wait_for(
                    socket.wait_closed(), timeout=settings.LOCAL_STT_SHUTDOWN_TIMEOUT_SECONDS
                )
            except (asyncio.TimeoutError, Exception):
                await self._close_socket()
        else:
            await self._close_socket()
        self._connected = False
        self._socket = None

    async def _close_socket(self) -> None:
        socket = self._socket
        self._socket = None
        self._connected = False
        if socket is not None:
            try:
                await socket.close()
            except Exception:
                pass
