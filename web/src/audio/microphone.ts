import { PcmAudioProcessor, type AudioWorkletNodeFactory } from './audioProcessor'
import {
  AudioCaptureError,
  AudioInputDevice,
  MicrophoneCaptureState,
  MicrophonePermissionState,
  PcmAudioChunk,
  TARGET_AUDIO_SAMPLE_RATE,
} from './audioTypes'

export interface MicrophoneCaptureOptions {
  mediaDevices?: MediaDevices
  createAudioContext?: () => AudioContext
  createProcessor?: (context: AudioContext) => PcmAudioProcessor
  workletNodeFactory?: AudioWorkletNodeFactory
  onStateChange?: (state: MicrophoneCaptureState) => void
  onPermissionChange?: (state: MicrophonePermissionState) => void
  onError?: (error: AudioCaptureError) => void
  onCaptureEnded?: () => void
}

/** Owns explicit browser microphone permission, capture, conversion, and teardown. */
export class MicrophoneCapture {
  state: MicrophoneCaptureState = 'idle'
  permissionState: MicrophonePermissionState = 'unknown'
  error: AudioCaptureError | null = null

  private readonly mediaDevices: MediaDevices | undefined
  private readonly createAudioContext: () => AudioContext
  private readonly createProcessor?: (context: AudioContext) => PcmAudioProcessor
  private readonly workletNodeFactory?: AudioWorkletNodeFactory
  private stream: MediaStream | null = null
  private context: AudioContext | null = null
  private processor: PcmAudioProcessor | null = null
  private endedHandler: (() => void) | null = null

  constructor(private readonly options: MicrophoneCaptureOptions = {}) {
    this.mediaDevices = options.mediaDevices ?? globalThis.navigator?.mediaDevices
    this.createAudioContext = options.createAudioContext ?? (() => new AudioContext())
    this.createProcessor = options.createProcessor
    this.workletNodeFactory = options.workletNodeFactory
  }

  get droppedChunks(): number {
    return this.processor?.droppedChunks ?? 0
  }

  async listInputDevices(): Promise<AudioInputDevice[]> {
    if (!this.mediaDevices?.enumerateDevices) return []
    const devices = await this.mediaDevices.enumerateDevices()
    return devices
      .filter((device) => device.kind === 'audioinput')
      .map((device, index) => ({
        deviceId: device.deviceId,
        label: device.label || `Microphone ${index + 1}`,
      }))
  }

  async start(deviceId?: string): Promise<void> {
    if (this.state === 'capturing') return
    if (!this.mediaDevices?.getUserMedia) {
      const error = new AudioCaptureError(
        'Microphone capture is not supported in this browser.',
        'unsupported',
      )
      this.setPermission('unsupported')
      this.fail(error)
      throw error
    }

    this.error = null
    this.setState('requesting_permission')
    this.setPermission('requesting')
    try {
      const stream = await this.mediaDevices.getUserMedia({
        audio: {
          ...(deviceId ? { deviceId: { exact: deviceId } } : {}),
          channelCount: { ideal: 1 },
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      })
      await this.startStream(stream, 'The selected microphone was disconnected.')
    } catch (caught) {
      await this.releaseResources()
      const error = this.toCaptureError(caught)
      if (error.code === 'permission_denied') this.setPermission('denied')
      else if (error.code === 'unsupported' || error.code === 'worklet_unavailable') this.setPermission('unsupported')
      this.fail(error)
      throw error
    }
  }

  /** Capture audio shared from a browser tab or desktop call through the browser picker. */
  async startTabAudio(): Promise<void> {
    if (this.state === 'capturing') return
    if (!this.mediaDevices?.getDisplayMedia) {
      const error = new AudioCaptureError(
        'Tab audio sharing is not supported in this browser. Use a current desktop browser.',
        'unsupported',
      )
      this.setPermission('unsupported')
      this.fail(error)
      throw error
    }

    this.error = null
    this.setState('requesting_permission')
    this.setPermission('requesting')
    try {
      const options = {
        audio: true,
        video: true,
        systemAudio: 'include',
        windowAudio: 'system',
        surfaceSwitching: 'include',
        // Allow selecting the current MeetMind tab when it hosts an embedded stream.
        selfBrowserSurface: 'include',
      } as DisplayMediaStreamOptions
      const stream = await this.mediaDevices.getDisplayMedia(options)
      if (stream.getAudioTracks().length === 0) {
        stream.getTracks().forEach((track) => track.stop())
        throw new AudioCaptureError(
          'No shared audio was detected. Select a tab with Share tab audio enabled, or a screen with system audio enabled.',
          'device_unavailable',
        )
      }
      await this.startStream(stream, null)
    } catch (caught) {
      await this.releaseResources()
      const error = this.toCaptureError(caught)
      if (error.code === 'permission_denied') this.setPermission('denied')
      else if (error.code === 'unsupported' || error.code === 'worklet_unavailable') this.setPermission('unsupported')
      this.fail(error)
      throw error
    }
  }

  private async startStream(stream: MediaStream, endedMessage: string | null): Promise<void> {
    this.stream = stream
    this.setPermission('granted')
    this.context = this.createAudioContext()
    if (!this.context.audioWorklet) {
      throw new AudioCaptureError(
        'AudioWorklet is unavailable. Use a current browser in a secure context.',
        'worklet_unavailable',
      )
    }
    this.processor = this.createProcessor
      ? this.createProcessor(this.context)
      : new PcmAudioProcessor(this.context, { targetSampleRate: TARGET_AUDIO_SAMPLE_RATE }, this.workletNodeFactory)
    await this.processor.connect(stream)
    await this.context.resume()

    this.endedHandler = () => {
      if (endedMessage) {
        this.fail(new AudioCaptureError(endedMessage, 'device_disconnected'))
      } else {
        this.setState('stopped')
        this.options.onCaptureEnded?.()
      }
      void this.releaseResources()
    }
    for (const track of stream.getAudioTracks()) track.addEventListener('ended', this.endedHandler, { once: true })
    this.setState('capturing')
  }

  readChunk(): Promise<PcmAudioChunk | null> {
    return this.processor?.readChunk() ?? Promise.resolve(null)
  }

  requeueChunk(chunk: PcmAudioChunk): void {
    this.processor?.buffer.requeueFront(chunk)
  }

  async stop(): Promise<void> {
    await this.releaseResources()
    if (this.state !== 'error') this.setState('stopped')
  }

  private toCaptureError(error: unknown): AudioCaptureError {
    if (error instanceof AudioCaptureError) return error
    const name = error && typeof error === 'object' && 'name' in error
      ? String((error as { name: unknown }).name)
      : ''
    if (name === 'NotAllowedError' || name === 'PermissionDeniedError' || name === 'SecurityError') {
      return new AudioCaptureError('Microphone permission was denied.', 'permission_denied')
    }
    if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
      return new AudioCaptureError('No microphone device was found.', 'device_not_found')
    }
    if (name === 'NotReadableError' || name === 'TrackStartError' || name === 'AbortError') {
      return new AudioCaptureError('The microphone is unavailable or already in use.', 'device_unavailable')
    }
    return new AudioCaptureError('Microphone capture could not be started.', 'unknown')
  }

  private fail(error: AudioCaptureError): void {
    this.error = error
    this.setState('error')
    this.options.onError?.(error)
  }

  private setState(state: MicrophoneCaptureState): void {
    this.state = state
    this.options.onStateChange?.(state)
  }

  private setPermission(state: MicrophonePermissionState): void {
    this.permissionState = state
    this.options.onPermissionChange?.(state)
  }

  private async releaseResources(): Promise<void> {
    if (this.stream && this.endedHandler) {
      for (const track of this.stream.getAudioTracks()) track.removeEventListener('ended', this.endedHandler)
    }
    this.endedHandler = null
    this.processor?.stop()
    this.processor = null
    this.stream?.getTracks().forEach((track) => track.stop())
    this.stream = null
    const context = this.context
    this.context = null
    if (context && context.state !== 'closed') {
      try {
        await context.close()
      } catch {
        // A browser can close the context as part of device loss or page teardown.
      }
    }
  }
}
