"""
Audio format validator and chunk sanity checker.
"""

from app.audio.base import AudioChunk, AudioProcessor
from app.audio.exceptions import MalformedAudioError, UnsupportedAudioFormatError
from app.audio.formats import AudioFormatSpec, validate_pcm16_chunk
from app.core.config import settings


class AudioValidator(AudioProcessor):
    """
    Validates that incoming audio chunks conform to format requirements
    and are not corrupted, truncated, or excessively large.
    """

    def __init__(
        self,
        max_chunk_bytes: int = settings.AUDIO_MAX_CHUNK_BYTES,
        allowed_sample_rates: tuple[int, ...] = (8000, 16000, 22050, 24000, 32000, 44100, 48000),
    ):
        self.max_chunk_bytes = max_chunk_bytes
        self.allowed_sample_rates = allowed_sample_rates

    def validate_spec(self, spec: AudioFormatSpec) -> None:
        """Validate sample rate, channels, and bit depth."""
        if spec.sample_rate not in self.allowed_sample_rates:
            raise UnsupportedAudioFormatError(
                f"Sample rate {spec.sample_rate} Hz is not supported. "
                f"Allowed rates: {self.allowed_sample_rates}"
            )

        if spec.channels not in (1, 2):
            raise UnsupportedAudioFormatError(
                f"Channel count {spec.channels} is not supported. Only mono (1) and stereo (2) are allowed."
            )

        if spec.bit_depth != 16:
            raise UnsupportedAudioFormatError(
                f"Bit depth {spec.bit_depth} is not supported. Only 16-bit linear PCM is allowed."
            )

    def process(self, chunk: AudioChunk) -> AudioChunk:
        """
        Validates chunk payload size and frame boundary alignment.
        Raises MalformedAudioError if invalid.
        """
        self.validate_spec(chunk.format_spec)

        if not chunk.data:
            raise MalformedAudioError("Audio chunk contains 0 bytes.")

        if len(chunk.data) > self.max_chunk_bytes:
            raise MalformedAudioError(
                f"Audio chunk of {len(chunk.data)} bytes exceeds maximum allowed limit of {self.max_chunk_bytes} bytes."
            )

        validate_pcm16_chunk(chunk.data, chunk.format_spec)
        return chunk
