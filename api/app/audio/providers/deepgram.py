"""
Deepgram WebSocket streaming speech-to-text client.
Connects to Deepgram's Live Streaming API (linear16/16kHz), streams raw audio chunks,
and emits partial and final transcription events.
"""

import asyncio
from collections.abc import Callable
import json
import urllib.parse

import websockets
from websockets.client import WebSocketClientProtocol

from app.audio.base import (
    AudioChunk,
    AudioSink,
    AudioStreamMetadata,
    TranscriptionCallback,
    TranscriptionEvent,
    TranscriptionEventType,
    TranscriptionProvider,
)
from app.audio.exceptions import TranscriptionServiceError
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class DeepgramStreamingClient(TranscriptionProvider, AudioSink):
    """
    Official Deepgram live streaming transcription client.
    Connects to wss://api.deepgram.com/v1/listen over secure WebSockets.
    """

    DEFAULT_BASE_URL = "wss://api.deepgram.com/v1/listen"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "nova-2",
        language: str = "en",
        punctuate: bool = True,
        interim_results: bool = True,
        smart_format: bool = True,
    ):
        self.api_key = api_key or settings.DEEPGRAM_API_KEY
        self.model = model
        self.language = language
        self.punctuate = punctuate
        self.interim_results = interim_results
        self.smart_format = smart_format

        self._ws: WebSocketClientProtocol | None = None
        self._receive_task: asyncio.Task | None = None
        self._callbacks: list[TranscriptionCallback] = []
        self._metadata: AudioStreamMetadata | None = None
        self._is_connected = False
        self._lock = asyncio.Lock()

    @property
    def name(self) -> str:
        return "Deepgram Nova-2"

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def register_callback(self, callback: TranscriptionCallback) -> None:
        """Register a callback for streaming transcription events."""
        self._callbacks.append(callback)

    def _build_ws_url(self, sample_rate: int, channels: int) -> str:
        """Construct the Deepgram Live Streaming API URL with audio query parameters."""
        params = {
            "encoding": "linear16",
            "sample_rate": str(sample_rate),
            "channels": str(channels),
            "model": self.model,
            "language": self.language,
            "punctuate": str(self.punctuate).lower(),
            "interim_results": str(self.interim_results).lower(),
            "smart_format": str(self.smart_format).lower(),
        }
        query_string = urllib.parse.urlencode(params)
        return f"{self.DEFAULT_BASE_URL}?{query_string}"

    async def connect(self, metadata: AudioStreamMetadata) -> None:
        """Establish WebSocket connection to Deepgram live API."""
        if not self.api_key:
            raise TranscriptionServiceError(
                "DEEPGRAM_API_KEY is not configured. Deepgram streaming requires a valid API key."
            )

        self._metadata = metadata
        ws_url = self._build_ws_url(
            sample_rate=metadata.format_spec.sample_rate,
            channels=metadata.format_spec.channels,
        )
        headers = {
            "Authorization": f"Token {self.api_key}",
            "User-Agent": f"MeetMind-AI/{settings.APP_VERSION}",
        }

        try:
            self._ws = await websockets.connect(
                ws_url,
                additional_headers=headers,
                ping_interval=20,
                ping_timeout=10,
                close_timeout=5,
            )
            self._is_connected = True
            self._receive_task = asyncio.create_task(
                self._receive_loop(),
                name=f"deepgram_rx_{metadata.stream_id}",
            )
            logger.info("Connected to Deepgram streaming API", stream_id=metadata.stream_id, model=self.model)
        except Exception as e:
            self._is_connected = False
            logger.error("Failed to connect to Deepgram streaming API", error=str(e), stream_id=metadata.stream_id)
            raise TranscriptionServiceError(f"Deepgram connection failed: {e}") from e

    async def send_audio(self, chunk: AudioChunk) -> None:
        """Stream raw linear16 PCM audio chunk to Deepgram."""
        if not self._is_connected or not self._ws:
            return

        try:
            await self._ws.send(chunk.data)
        except Exception as e:
            logger.error("Error sending audio frame to Deepgram", error=str(e), stream_id=chunk.stream_id)
            self._is_connected = False

    async def write_chunk(self, chunk: AudioChunk) -> None:
        """AudioSink implementation."""
        await self.send_audio(chunk)

    async def _receive_loop(self) -> None:
        """Asynchronous reader for Deepgram response frames."""
        try:
            assert self._ws is not None
            async for raw_message in self._ws:
                if isinstance(raw_message, str):
                    try:
                        data = json.loads(raw_message)
                        await self._handle_deepgram_message(data)
                    except json.JSONDecodeError:
                        continue
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning("Deepgram receive loop terminated", error=str(e))
        finally:
            self._is_connected = False

    async def _handle_deepgram_message(self, data: dict) -> None:
        """Parse Deepgram JSON message and trigger registered callbacks."""
        msg_type = data.get("type")

        if msg_type == "Results":
            channel = data.get("channel", {})
            alternatives = channel.get("alternatives", [])
            if not alternatives:
                return

            best_alt = alternatives[0]
            transcript = best_alt.get("transcript", "").strip()
            if not transcript:
                return

            is_final = data.get("is_final", False)
            event_type = TranscriptionEventType.FINAL if is_final else TranscriptionEventType.PARTIAL

            stream_id = self._metadata.stream_id if self._metadata else "unknown"
            event = TranscriptionEvent(
                stream_id=stream_id,
                event_type=event_type,
                transcript=transcript,
                confidence=float(best_alt.get("confidence", 1.0)),
                is_final=is_final,
                start_ms=float(data.get("start", 0.0)) * 1000.0,
                duration_ms=float(data.get("duration", 0.0)) * 1000.0,
                speaker=best_alt.get("speaker"),
                words=best_alt.get("words", []),
                raw_payload=data,
            )

            # Dispatch to callbacks
            for cb in self._callbacks:
                try:
                    await cb(event)
                except Exception as e:
                    logger.error("Error in transcription callback", error=str(e))

    async def close(self) -> None:
        """Send graceful CloseStream JSON message and close WebSocket connection."""
        async with self._lock:
            if not self._is_connected and not self._ws:
                return

            self._is_connected = False

            if self._ws:
                try:
                    # Deepgram expects a close control frame or empty byte array to finish
                    await self._ws.send(json.dumps({"type": "CloseStream"}))
                    await asyncio.sleep(0.1)
                    await self._ws.close()
                except Exception:
                    pass
                self._ws = None

            if self._receive_task and not self._receive_task.done():
                self._receive_task.cancel()
                self._receive_task = None

            logger.info("Deepgram streaming client closed gracefully")
