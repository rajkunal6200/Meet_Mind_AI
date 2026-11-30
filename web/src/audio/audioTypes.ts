export const TARGET_AUDIO_SAMPLE_RATE = 16_000
export const TARGET_AUDIO_CHANNELS = 1
export const TARGET_AUDIO_BIT_DEPTH = 16
export const DEFAULT_AUDIO_CHUNK_DURATION_MS = 100

export interface PcmAudioChunk {
  sequenceNumber: number
  timestampMs: number
  data: ArrayBuffer
}

export type MicrophoneCaptureState =
  | 'idle'
  | 'requesting_permission'
  | 'capturing'
  | 'stopped'
  | 'error'

export type MicrophonePermissionState =
  | 'unknown'
  | 'requesting'
  | 'granted'
  | 'denied'
  | 'unsupported'

export type AudioCaptureErrorCode =
  | 'permission_denied'
  | 'device_not_found'
  | 'device_unavailable'
  | 'device_disconnected'
  | 'unsupported'
  | 'worklet_unavailable'
  | 'unknown'

export class AudioCaptureError extends Error {
  constructor(
    message: string,
    readonly code: AudioCaptureErrorCode,
  ) {
    super(message)
    this.name = 'AudioCaptureError'
  }
}

export interface AudioInputDevice {
  deviceId: string
  label: string
}
