"""
Audio resampler: converts arbitrary PCM sample rates to standard 16 kHz.
Uses audioop.ratecv when available, with a pure Python linear interpolation fallback.
"""

import array
import math
import warnings

from app.audio.base import AudioChunk, AudioProcessor
from app.audio.formats import AudioFormatSpec

# Detect audioop availability (standard in Python 3.12, removed in Python 3.13)
try:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import audioop
    _HAS_AUDIOOP = True
except ImportError:
    _HAS_AUDIOOP = False


class AudioResampler(AudioProcessor):
    """
    Resamples 16-bit linear PCM audio to a target sample rate (default 16,000 Hz).
    Preserves audio continuity across consecutive chunk boundaries via rate conversion state.
    """

    def __init__(self, target_sample_rate: int = 16000):
        self.target_sample_rate = target_sample_rate
        self._ratecv_state: tuple | None = None

    def process(self, chunk: AudioChunk) -> AudioChunk:
        """Resample chunk if source sample rate differs from target sample rate."""
        spec = chunk.format_spec
        if spec.sample_rate == self.target_sample_rate:
            return chunk

        source_rate = spec.sample_rate
        data = chunk.data

        if _HAS_AUDIOOP:
            try:
                resampled_data, self._ratecv_state = audioop.ratecv(
                    data,
                    2,  # sample width (16-bit = 2 bytes)
                    spec.channels,
                    source_rate,
                    self.target_sample_rate,
                    self._ratecv_state,
                )
            except Exception:
                resampled_data = self._resample_linear_fallback(data, source_rate, self.target_sample_rate)
        else:
            resampled_data = self._resample_linear_fallback(data, source_rate, self.target_sample_rate)

        new_spec = AudioFormatSpec(
            sample_rate=self.target_sample_rate,
            channels=spec.channels,
            bit_depth=spec.bit_depth,
            format=spec.format,
        )

        duration_ms = new_spec.calculate_duration_ms(len(resampled_data))
        return AudioChunk(
            stream_id=chunk.stream_id,
            sequence_number=chunk.sequence_number,
            timestamp_ms=chunk.timestamp_ms,
            duration_ms=duration_ms,
            data=resampled_data,
            format_spec=new_spec,
            is_speech=chunk.is_speech,
        )

    def _resample_linear_fallback(self, data: bytes, in_rate: int, out_rate: int) -> bytes:
        """
        Pure Python linear interpolation resampler for environments without audioop.
        """
        samples = array.array("h")
        samples.frombytes(data)

        if not samples:
            return data

        ratio = in_rate / out_rate
        out_length = int(len(samples) * out_rate / in_rate)
        out_samples = array.array("h")

        for i in range(out_length):
            src_pos = i * ratio
            src_idx = int(src_pos)
            frac = src_pos - src_idx

            if src_idx >= len(samples) - 1:
                val = samples[-1]
            else:
                val = int(samples[src_idx] * (1.0 - frac) + samples[src_idx + 1] * frac)

            clamped = max(-32768, min(32767, val))
            out_samples.append(clamped)

        return out_samples.tobytes()

    def reset_state(self) -> None:
        """Reset internal rate converter filter state."""
        self._ratecv_state = None
