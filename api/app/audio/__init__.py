"""
MeetMind AI Audio Ingestion & Streaming Infrastructure.
"""

from app.audio.base import (
    AudioChunk,
    AudioProvider,
    AudioProcessor,
    AudioSink,
    AudioSource,
    AudioStreamMetadata,
    BufferMetrics,
    StreamStatus,
    TranscriptionCallback,
    TranscriptionEvent,
    TranscriptionEventType,
    TranscriptionProvider,
)
from app.audio.buffer import AudioBuffer, OverflowPolicy
from app.audio.exceptions import (
    AudioBufferOverflowError,
    AudioError,
    AudioStreamClosedError,
    DuplicateChunkError,
    MalformedAudioError,
    TranscriptionServiceError,
    UnsupportedAudioFormatError,
)
from app.audio.formats import (
    AudioContainer,
    AudioFormat,
    AudioFormatSpec,
    STANDARD_AUDIO_SPEC,
    detect_audio_format,
    parse_wav_header,
    validate_pcm16_chunk,
)
from app.audio.manager import AudioStreamManager, get_audio_stream_manager
from app.audio.providers.mock_audio import MockAudioProvider
from app.audio.stream import AudioStream

__all__ = [
    "AudioChunk",
    "AudioProvider",
    "AudioProcessor",
    "AudioSink",
    "AudioSource",
    "AudioStreamMetadata",
    "BufferMetrics",
    "StreamStatus",
    "TranscriptionCallback",
    "TranscriptionEvent",
    "TranscriptionEventType",
    "TranscriptionProvider",
    "AudioBuffer",
    "OverflowPolicy",
    "AudioBufferOverflowError",
    "AudioError",
    "AudioStreamClosedError",
    "DuplicateChunkError",
    "MalformedAudioError",
    "TranscriptionServiceError",
    "UnsupportedAudioFormatError",
    "AudioFormat",
    "AudioFormatSpec",
    "STANDARD_AUDIO_SPEC",
    "detect_audio_format",
    "parse_wav_header",
    "validate_pcm16_chunk",
    "AudioStreamManager",
    "get_audio_stream_manager",
    "MockAudioProvider",
    "AudioStream",
]
