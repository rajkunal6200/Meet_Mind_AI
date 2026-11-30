"""
Audio ingestion and processing exception hierarchy.
"""

from typing import Any


class AudioError(Exception):
    """Base exception for all audio processing and streaming errors."""

    def __init__(self, message: str, stream_id: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.stream_id = stream_id
        self.details = details or {}


class AudioBufferOverflowError(AudioError):
    """Raised when an audio buffer exceeds its bounded capacity and backpressure policy triggers an error."""
    pass


class MalformedAudioError(AudioError):
    """Raised when an incoming audio payload is corrupt, truncated, or fails format validation."""
    pass


class UnsupportedAudioFormatError(AudioError):
    """Raised when an unsupported audio encoding, sample rate, or container is received."""
    pass


class AudioStreamClosedError(AudioError):
    """Raised when an operation is attempted on an audio stream that has already terminated."""
    pass


class DuplicateChunkError(AudioError):
    """Raised when an audio chunk with an already processed sequence number is received."""
    pass


class TranscriptionServiceError(AudioError):
    """Raised when a downstream transcription service (e.g. Deepgram) encounters an unrecoverable error."""
    pass
