"""
Audio formats, codec specifications, header inspection, and validation utilities.
"""

from dataclasses import dataclass
from enum import Enum
import io
import struct
import wave

from app.audio.exceptions import MalformedAudioError, UnsupportedAudioFormatError


class AudioFormat(str, Enum):
    """Supported audio encodings and container formats."""
    PCM16 = "pcm16"
    WAV = "wav"
    WEBM = "webm"
    OPUS = "opus"
    UNKNOWN = "unknown"


class AudioContainer(str, Enum):
    """Supported container formats."""
    RAW = "raw"
    RIFF_WAV = "riff_wav"
    OGG = "ogg"
    MATROSKA_WEBM = "webm"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class AudioFormatSpec:
    """Standardized representation of audio track parameters."""
    sample_rate: int = 16000
    channels: int = 1
    bit_depth: int = 16
    format: AudioFormat = AudioFormat.PCM16

    @property
    def bytes_per_sample(self) -> int:
        return self.bit_depth // 8

    @property
    def bytes_per_frame(self) -> int:
        return self.channels * self.bytes_per_sample

    @property
    def bytes_per_second(self) -> int:
        return self.sample_rate * self.bytes_per_frame

    def calculate_duration_ms(self, byte_count: int) -> float:
        """Calculate duration in milliseconds from byte count."""
        if self.bytes_per_second == 0:
            return 0.0
        return (byte_count / self.bytes_per_second) * 1000.0

    def calculate_byte_count(self, duration_ms: float) -> int:
        """Calculate number of bytes for a given duration in milliseconds."""
        return int((duration_ms / 1000.0) * self.bytes_per_second)


# MeetMind standard internal audio specification (16kHz, mono, 16-bit linear PCM)
STANDARD_AUDIO_SPEC = AudioFormatSpec(
    sample_rate=16000,
    channels=1,
    bit_depth=16,
    format=AudioFormat.PCM16,
)


def detect_audio_format(data: bytes) -> AudioFormat:
    """
    Inspect magic bytes / container headers to identify the audio format.
    Does NOT assume unformatted bytes are PCM16 without prior specification.
    """
    if len(data) < 4:
        return AudioFormat.UNKNOWN

    # RIFF WAV: 'RIFF'....'WAVE'
    if data[:4] == b"RIFF" and len(data) >= 12 and data[8:12] == b"WAVE":
        return AudioFormat.WAV

    # WebM / Matroska: standard EBML header signature (\x1a\x45\xdf\xa3)
    if data[:4] == b"\x1a\x45\xdf\xa3":
        return AudioFormat.WEBM

    # Ogg Opus container: 'OggS'
    if data[:4] == b"OggS":
        return AudioFormat.OPUS

    return AudioFormat.UNKNOWN


def parse_wav_header(data: bytes) -> tuple[AudioFormatSpec, bytes]:
    """
    Parse a RIFF/WAVE header and extract format specification and raw PCM data.
    Raises MalformedAudioError if header is invalid or corrupted.
    """
    if len(data) < 44:
        raise MalformedAudioError("WAV data is too short to contain a valid RIFF header.")

    try:
        with io.BytesIO(data) as bio:
            with wave.open(bio, "rb") as wf:
                channels = wf.getnchannels()
                sample_rate = wf.getframerate()
                sample_width = wf.getsampwidth()
                bit_depth = sample_width * 8
                raw_pcm = wf.readframes(wf.getnframes())

                if bit_depth != 16:
                    raise UnsupportedAudioFormatError(
                        f"Unsupported bit depth: {bit_depth}-bit. Only 16-bit PCM is supported."
                    )

                spec = AudioFormatSpec(
                    sample_rate=sample_rate,
                    channels=channels,
                    bit_depth=bit_depth,
                    format=AudioFormat.PCM16,
                )
                return spec, raw_pcm
    except wave.Error as e:
        raise MalformedAudioError(f"Corrupt or invalid WAV header: {e}") from e
    except Exception as e:
        if isinstance(e, (MalformedAudioError, UnsupportedAudioFormatError)):
            raise
        raise MalformedAudioError(f"Failed to parse WAV payload: {e}") from e


def validate_pcm16_chunk(data: bytes, spec: AudioFormatSpec) -> None:
    """
    Validate that a raw PCM chunk aligns with the frame boundary of the format specification.
    """
    if spec.format != AudioFormat.PCM16:
        raise UnsupportedAudioFormatError(
            f"Unsupported audio encoding: {spec.format}. Only PCM16 is supported."
        )
    if spec.bit_depth != 16:
        raise UnsupportedAudioFormatError(
            f"Unsupported bit depth: {spec.bit_depth}. Only 16-bit PCM is supported."
        )
    if spec.sample_rate <= 0:
        raise MalformedAudioError("PCM sample rate must be positive.")
    if spec.channels not in (1, 2):
        raise UnsupportedAudioFormatError("PCM audio must have one or two channels.")

    frame_size = spec.bytes_per_frame
    if frame_size <= 0:
        raise MalformedAudioError("Invalid frame size calculated from AudioFormatSpec.")

    if len(data) == 0:
        raise MalformedAudioError("Empty audio chunk received.")

    if len(data) % frame_size != 0:
        raise MalformedAudioError(
            f"PCM chunk size ({len(data)} bytes) does not align with frame size ({frame_size} bytes)."
        )
