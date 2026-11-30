"""Provider independent real-time transcription architecture."""

from app.audio.transcription.base import TranscriptionEventCallback, TranscriptionProvider
from app.audio.transcription.events import TranscriptionEvent
from app.audio.transcription.manager import TranscriptionManager
from app.audio.transcription.providers.deepgram import DeepgramTranscriptionProvider
from app.audio.transcription.providers.mock import MockTranscriptionProvider

__all__ = [
    "TranscriptionEvent",
    "TranscriptionEventCallback",
    "TranscriptionManager",
    "TranscriptionProvider",
    "DeepgramTranscriptionProvider",
    "MockTranscriptionProvider",
]
