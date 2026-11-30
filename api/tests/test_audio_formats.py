"""
Unit tests for Audio Formats, RIFF parsing, validation, normalization, and resampling.
"""

import array
import io
import wave
import pytest

from app.audio.base import AudioChunk
from app.audio.exceptions import MalformedAudioError, UnsupportedAudioFormatError
from app.audio.formats import (
    AudioContainer,
    AudioFormat,
    AudioFormatSpec,
    STANDARD_AUDIO_SPEC,
    detect_audio_format,
    parse_wav_header,
    validate_pcm16_chunk,
)
from app.audio.processors.normalizer import AudioNormalizer
from app.audio.processors.resampler import AudioResampler
from app.audio.processors.validator import AudioValidator


def make_wav_bytes(sample_rate: int = 16000, channels: int = 1, num_samples: int = 1600) -> bytes:
    """Helper to synthesize valid RIFF WAV bytes."""
    bio = io.BytesIO()
    with wave.open(bio, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        # 16-bit sine or silent samples
        samples = array.array("h", [1000] * num_samples * channels)
        wf.writeframes(samples.tobytes())
    return bio.getvalue()


class TestAudioFormats:
    """Tests for format detection and WAV parsing."""

    def test_detect_audio_format(self) -> None:
        wav_data = make_wav_bytes()
        assert detect_audio_format(wav_data) == AudioFormat.WAV

        webm_data = b"\x1a\x45\xdf\xa3\x9f\x42\x86"
        assert detect_audio_format(webm_data) == AudioFormat.WEBM

        opus_data = b"OggS\x00\x02\x00\x00"
        assert detect_audio_format(opus_data) == AudioFormat.OPUS

        raw_pcm = b"\x00\x01\x02\x03"
        assert detect_audio_format(raw_pcm) == AudioFormat.UNKNOWN

    def test_parse_valid_wav_header(self) -> None:
        wav_data = make_wav_bytes(sample_rate=44100, channels=2, num_samples=882)
        spec, raw_pcm = parse_wav_header(wav_data)

        assert spec.sample_rate == 44100
        assert spec.channels == 2
        assert spec.bit_depth == 16
        assert len(raw_pcm) == 882 * 2 * 2  # 882 samples * 2 channels * 2 bytes

    def test_parse_corrupt_wav_raises(self) -> None:
        with pytest.raises(MalformedAudioError):
            parse_wav_header(b"RIFFshort")

    def test_pcm_validation(self) -> None:
        spec = STANDARD_AUDIO_SPEC  # 16kHz, mono, 16-bit -> frame size 2 bytes
        # Aligned: 4 bytes (2 frames)
        validate_pcm16_chunk(b"\x00\x00\x00\x00", spec)

        # Unaligned: 3 bytes
        with pytest.raises(MalformedAudioError):
            validate_pcm16_chunk(b"\x00\x00\x00", spec)

        # Empty
        with pytest.raises(MalformedAudioError):
            validate_pcm16_chunk(b"", spec)


class TestAudioProcessors:
    """Tests for Validator, Normalizer, and Resampler."""

    def test_validator_rejects_huge_chunk(self) -> None:
        validator = AudioValidator(max_chunk_bytes=1000)
        chunk = AudioChunk(
            stream_id="test",
            sequence_number=0,
            timestamp_ms=0,
            duration_ms=100,
            data=b"\x00" * 2000,
            format_spec=STANDARD_AUDIO_SPEC,
        )
        with pytest.raises(MalformedAudioError):
            validator.process(chunk)

    def test_validator_rejects_unsupported_rate(self) -> None:
        validator = AudioValidator()
        weird_spec = AudioFormatSpec(sample_rate=12345, channels=1, bit_depth=16)
        chunk = AudioChunk(
            stream_id="test",
            sequence_number=0,
            timestamp_ms=0,
            duration_ms=100,
            data=b"\x00" * 100,
            format_spec=weird_spec,
        )
        with pytest.raises(UnsupportedAudioFormatError):
            validator.process(chunk)

    def test_normalizer_stereo_to_mono(self) -> None:
        normalizer = AudioNormalizer()
        stereo_spec = AudioFormatSpec(sample_rate=16000, channels=2, bit_depth=16)

        # 2 samples: Left=1000, Right=3000 -> Expected mono avg = 2000
        samples = array.array("h", [1000, 3000, 2000, 4000])
        chunk = AudioChunk(
            stream_id="test",
            sequence_number=0,
            timestamp_ms=0,
            duration_ms=50,
            data=samples.tobytes(),
            format_spec=stereo_spec,
        )

        out = normalizer.process(chunk)
        assert out.format_spec.channels == 1
        mono_samples = array.array("h")
        mono_samples.frombytes(out.data)
        assert len(mono_samples) == 2
        assert mono_samples[0] == 2000
        assert mono_samples[1] == 3000

    def test_resampler_downsample(self) -> None:
        resampler = AudioResampler(target_sample_rate=16000)
        spec_48k = AudioFormatSpec(sample_rate=48000, channels=1, bit_depth=16)

        # 4800 samples at 48kHz = 100ms
        samples = array.array("h", [500] * 4800)
        chunk = AudioChunk(
            stream_id="test",
            sequence_number=0,
            timestamp_ms=0,
            duration_ms=100.0,
            data=samples.tobytes(),
            format_spec=spec_48k,
        )

        out = resampler.process(chunk)
        assert out.format_spec.sample_rate == 16000
        # 100ms at 16kHz = 1600 samples = 3200 bytes
        out_samples = array.array("h")
        out_samples.frombytes(out.data)
        assert abs(len(out_samples) - 1600) <= 2  # Close within rounding tolerance
