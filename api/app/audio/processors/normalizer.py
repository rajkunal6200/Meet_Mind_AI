"""
Audio normalizer: gain scaling, stereo-to-mono downmixing, and int16 clamping.
"""

import array
import struct

from app.audio.base import AudioChunk, AudioProcessor
from app.audio.formats import AudioFormatSpec


class AudioNormalizer(AudioProcessor):
    """
    Normalizes audio chunks:
    - Downmixes stereo (2-channel) PCM16 to mono (1-channel)
    - Removes DC bias offset
    - Applies gain multiplier with int16 range clamping [-32768, 32767]
    """

    def __init__(self, target_gain: float = 1.0, remove_dc_offset: bool = False):
        self.target_gain = target_gain
        self.remove_dc_offset = remove_dc_offset

    def process(self, chunk: AudioChunk) -> AudioChunk:
        """Process and normalize the audio chunk."""
        data = chunk.data
        spec = chunk.format_spec

        # 1. Downmix stereo to mono if needed
        if spec.channels == 2:
            data = self._downmix_stereo_to_mono(data)
            spec = AudioFormatSpec(
                sample_rate=spec.sample_rate,
                channels=1,
                bit_depth=spec.bit_depth,
                format=spec.format,
            )

        # 2. Apply DC offset removal and gain scaling if requested
        if self.remove_dc_offset or self.target_gain != 1.0:
            data = self._apply_gain_and_dc(data, self.target_gain, self.remove_dc_offset)

        duration_ms = spec.calculate_duration_ms(len(data))
        return AudioChunk(
            stream_id=chunk.stream_id,
            sequence_number=chunk.sequence_number,
            timestamp_ms=chunk.timestamp_ms,
            duration_ms=duration_ms,
            data=data,
            format_spec=spec,
            is_speech=chunk.is_speech,
        )

    def _downmix_stereo_to_mono(self, data: bytes) -> bytes:
        """Average left and right 16-bit PCM channels into a single mono stream."""
        samples = array.array("h")
        samples.frombytes(data)

        mono_samples = array.array("h")
        # Step through in pairs of (left, right)
        for i in range(0, len(samples), 2):
            left = samples[i]
            right = samples[i + 1] if i + 1 < len(samples) else left
            avg = (left + right) // 2
            mono_samples.append(avg)

        return mono_samples.tobytes()

    def _apply_gain_and_dc(self, data: bytes, gain: float, remove_dc: bool) -> bytes:
        """Apply gain multiplier and optional DC offset removal with clamping."""
        samples = array.array("h")
        samples.frombytes(data)

        if not samples:
            return data

        dc_offset = 0.0
        if remove_dc:
            dc_offset = sum(samples) / len(samples)

        result = array.array("h")
        for s in samples:
            val = (s - dc_offset) * gain
            # Clamp to int16 range
            clamped = max(-32768, min(32767, int(val)))
            result.append(clamped)

        return result.tobytes()
