"""Deepgram's asynchronous real-time speech-to-text WebSocket provider."""

import asyncio
from collections.abc import AsyncIterator
import inspect
import json
import math
import urllib.parse
from typing import Any

import websockets

from app.audio.base import AudioChunk, AudioStreamMetadata
from app.audio.exceptions import TranscriptionServiceError
from app.audio.formats import AudioFormat, validate_pcm16_chunk
from app.audio.transcription.base import TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent
from app.core.config import settings


class DeepgramTranscriptionProvider(TranscriptionProvider):
    """Streams raw PCM16 chunks to Deepgram and yields structured live results."""

    DEFAULT_BASE_URL = "wss://api.deepgram.com/v1/listen"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        language: str | None = None,
        diarization_enabled: bool | None = None,
        keepalive_interval_seconds: float = 4.0,
    ) -> None:
        self._api_key = settings.DEEPGRAM_API_KEY if api_key is None else api_key
        self.model = model or settings.DEEPGRAM_MODEL
        self.language = language or settings.DEEPGRAM_LANGUAGE
        self.diarization_enabled = (
            settings.DEEPGRAM_DIARIZATION_ENABLED
            if diarization_enabled is None
            else diarization_enabled
        )
        self._ws: Any | None = None
        self._metadata: AudioStreamMetadata | None = None
        self._sample_rate = settings.DEEPGRAM_SAMPLE_RATE
        self._channels = 1
        self._connected = False
        self._closing = False
        self._send_lock = asyncio.Lock()
        self._keepalive_interval_seconds = keepalive_interval_seconds
        self._keepalive_task: asyncio.Task[None] | None = None
        if not math.isfinite(keepalive_interval_seconds) or keepalive_interval_seconds <= 0:
            raise ValueError("keepalive_interval_seconds must be finite and positive")

    @property
    def name(self) -> str:
        return "deepgram"

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _build_ws_url(self, sample_rate: int, channels: int) -> str:
        """Build a server-side Live Audio URL using only non-secret query values."""
        params: dict[str, str] = {
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": str(channels),
            "model": self.model,
            "language": self.language,
            "interim_results": "true",
            "punctuate": "true",
            "smart_format": "true",
        }
        if self.diarization_enabled:
            params["diarize_model"] = "latest"
        return f"{self.DEFAULT_BASE_URL}?{urllib.parse.urlencode(params)}"

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        """Open the secure Deepgram WebSocket for this stream's PCM format."""
        if not self._api_key:
            raise TranscriptionServiceError(
                "DEEPGRAM_API_KEY is not configured. Deepgram streaming requires a valid API key.",
                stream_id=metadata.stream_id,
            )
        if self._connected:
            if self._metadata and self._metadata.stream_id == metadata.stream_id:
                return
            raise TranscriptionServiceError(
                "Deepgram provider is already connected to another stream.",
                stream_id=metadata.stream_id,
            )

        spec = metadata.format_spec
        if spec.format != AudioFormat.PCM16 or spec.bit_depth != 16:
            raise TranscriptionServiceError(
                "Deepgram live streaming requires PCM16 audio.",
                stream_id=metadata.stream_id,
            )
        if spec.sample_rate <= 0 or spec.channels not in (1, 2):
            raise TranscriptionServiceError(
                "Deepgram live streaming requires a positive sample rate and one or two channels.",
                stream_id=metadata.stream_id,
            )

        self._metadata = metadata
        self._sample_rate = spec.sample_rate
        self._channels = spec.channels
        self._closing = False
        url = self._build_ws_url(self._sample_rate, self._channels)
        try:
            try:
                connect_parameters = inspect.signature(websockets.connect).parameters
                accepts_keyword_arguments = any(
                    parameter.kind == inspect.Parameter.VAR_KEYWORD
                    for parameter in connect_parameters.values()
                )
                header_parameter = (
                    "additional_headers"
                    if "additional_headers" in connect_parameters or accepts_keyword_arguments
                    else "extra_headers"
                )
            except (TypeError, ValueError):
                header_parameter = "additional_headers"
            connect_options: dict[str, Any] = {
                header_parameter: {"Authorization": f"Token {self._api_key}"},
                "open_timeout": 10,
                "ping_interval": 20,
                "ping_timeout": 10,
                "close_timeout": 5,
            }
            self._ws = await websockets.connect(
                url,
                **connect_options,
            )
            self._connected = True
            self._keepalive_task = asyncio.create_task(
                self._keepalive_loop(),
                name=f"deepgram_keepalive_{metadata.stream_id}",
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._ws = None
            self._connected = False
            response = getattr(exc, "response", None)
            headers = getattr(exc, "headers", None) or getattr(response, "headers", None)
            details: dict[str, Any] = {}
            if headers:
                for source, target in (("dg-error", "provider_error"), ("dg-request-id", "request_id")):
                    value = headers.get(source)
                    if value:
                        details[target] = str(value)
            status_code = getattr(response, "status_code", None)
            if status_code is not None:
                details["status_code"] = status_code
            raise TranscriptionServiceError(
                "Deepgram WebSocket connection failed.",
                stream_id=metadata.stream_id,
                details=details,
            ) from exc

    async def send_audio(self, chunk: AudioChunk) -> None:
        """Send one validated raw PCM16 frame as a binary WebSocket message."""
        if not self._connected or self._ws is None or self._closing:
            raise TranscriptionServiceError(
                "Deepgram provider is not connected.",
                stream_id=chunk.stream_id,
            )
        if self._metadata and chunk.stream_id != self._metadata.stream_id:
            raise TranscriptionServiceError(
                "Audio chunk does not belong to this Deepgram stream.",
                stream_id=chunk.stream_id,
            )
        if not chunk.data:
            raise TranscriptionServiceError(
                "Cannot send an empty audio chunk to Deepgram.",
                stream_id=chunk.stream_id,
            )

        try:
            validate_pcm16_chunk(chunk.data, chunk.format_spec)
        except Exception as exc:
            raise TranscriptionServiceError(
                "Deepgram only accepts valid PCM16 audio chunks.",
                stream_id=chunk.stream_id,
            ) from exc
        if (
            chunk.format_spec.sample_rate != self._sample_rate
            or chunk.format_spec.channels != self._channels
        ):
            raise TranscriptionServiceError(
                "Audio chunk format does not match the connected Deepgram stream.",
                stream_id=chunk.stream_id,
            )

        try:
            async with self._send_lock:
                if self._closing or self._ws is None:
                    raise TranscriptionServiceError(
                        "Deepgram provider is closing.",
                        stream_id=chunk.stream_id,
                    )
                await self._ws.send(chunk.data)
        except asyncio.CancelledError:
            raise
        except TranscriptionServiceError:
            raise
        except Exception as exc:
            self._connected = False
            raise TranscriptionServiceError(
                "Failed to send audio to Deepgram.",
                stream_id=chunk.stream_id,
            ) from exc

    def receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        """Yield parsed Results messages until the socket closes."""
        return self._receive_transcription_events()

    async def _receive_transcription_events(self) -> AsyncIterator[TranscriptionEvent]:
        ws = self._ws
        if ws is None:
            raise TranscriptionServiceError("Deepgram provider is not connected.")

        try:
            async for raw_message in ws:
                if not isinstance(raw_message, str):
                    continue
                try:
                    message = json.loads(raw_message)
                except json.JSONDecodeError:
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("type") == "Error":
                    description = message.get("description") or message.get("message") or "Provider error"
                    raise TranscriptionServiceError(
                        f"Deepgram returned an API error: {description}",
                        stream_id=self._metadata.stream_id if self._metadata else None,
                        details={"provider_error": str(description)},
                    )
                event = self._parse_result(message)
                if event is not None:
                    yield event
        except asyncio.CancelledError:
            raise
        except TranscriptionServiceError:
            raise
        except Exception as exc:
            if not self._closing:
                raise TranscriptionServiceError(
                    "Deepgram transcription receive failed.",
                    stream_id=self._metadata.stream_id if self._metadata else None,
                ) from exc
        finally:
            if ws is self._ws and self._closing:
                self._connected = False

        if not self._closing:
            self._connected = False
            raise TranscriptionServiceError(
                "Deepgram WebSocket closed unexpectedly.",
                stream_id=self._metadata.stream_id if self._metadata else None,
            )

    async def _keepalive_loop(self) -> None:
        """Send text KeepAlive frames during input silence to prevent idle timeout."""
        try:
            while self._connected and not self._closing:
                await asyncio.sleep(self._keepalive_interval_seconds)
                async with self._send_lock:
                    if not self._connected or self._closing or self._ws is None:
                        return
                    await self._ws.send(json.dumps({"type": "KeepAlive"}))
        except asyncio.CancelledError:
            raise
        except Exception:
            self._connected = False

    def _parse_result(self, message: dict[str, Any]) -> TranscriptionEvent | None:
        """Map a Deepgram Results frame into a provider-independent event."""
        if message.get("type") != "Results" or self._metadata is None:
            return None
        channel = message.get("channel") or {}
        alternatives = channel.get("alternatives") or []
        if not alternatives or not isinstance(alternatives[0], dict):
            return None

        alternative = alternatives[0]
        transcript = str(alternative.get("transcript") or "").strip()
        if not transcript:
            return None

        words = alternative.get("words") or []
        if not isinstance(words, list):
            words = []
        else:
            words = [word for word in words if isinstance(word, dict)]
        word_speakers = [
            word.get("speaker")
            for word in words
            if isinstance(word, dict) and word.get("speaker") is not None
        ]
        speaker_id: str | int | None = word_speakers[0] if word_speakers else None

        word_starts = [
            float(word["start"])
            for word in words
            if isinstance(word, dict) and "start" in word
        ]
        word_ends = [
            float(word["end"])
            for word in words
            if isinstance(word, dict) and "end" in word
        ]
        message_start = message.get("start")
        start = float(
            message_start if message_start is not None else (min(word_starts) if word_starts else 0.0)
        )
        duration = float(message.get("duration") or 0.0)
        if not duration and word_ends:
            duration = max(word_ends) - start
        end = max(start, start + duration)

        confidence = float(alternative.get("confidence", 1.0) or 0.0)
        confidence = min(1.0, max(0.0, confidence))
        return TranscriptionEvent(
            meeting_id=self._metadata.meeting_id,
            stream_id=self._metadata.stream_id,
            transcript_text=transcript,
            is_final=bool(message.get("is_final", False)),
            speaker_id=speaker_id,
            start_timestamp=max(0.0, start),
            end_timestamp=max(0.0, end),
            confidence=confidence,
            provider=self.name,
            words=words,
        )

    async def close(self) -> None:
        """Send Deepgram CloseStream and finish the WebSocket close handshake."""
        keepalive_task = self._keepalive_task
        self._keepalive_task = None
        if keepalive_task and not keepalive_task.done():
            keepalive_task.cancel()
            await asyncio.gather(keepalive_task, return_exceptions=True)

        async with self._send_lock:
            ws = self._ws
            if ws is None:
                self._connected = False
                self._closing = True
                return
            self._closing = True
            self._connected = False
            try:
                await ws.send(json.dumps({"type": "CloseStream"}))
            except Exception:
                # Always attempt the WebSocket close even if the flush frame fails.
                pass
            try:
                await ws.close()
            except Exception:
                pass
            finally:
                if self._ws is ws:
                    self._ws = None
