import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useMeetingAudioCapture } from '@/hooks/useMeetingAudioCapture'
import { useAuthStore } from '@/stores/authStore'
import { meetingsService } from '@/services/meetings'
import type { PcmAudioChunk, MicrophoneCaptureState, MicrophonePermissionState } from '@/audio/audioTypes'

interface CaptureOptions {
  onStateChange?: (state: MicrophoneCaptureState) => void
  onPermissionChange?: (state: MicrophonePermissionState) => void
  onError?: (error: { code: string; message: string }) => void
}

interface FakeCapture {
  options: CaptureOptions
  chunks: PcmAudioChunk[]
  waiters: Array<(chunk: PcmAudioChunk | null) => void>
  droppedChunks: number
  start(deviceId?: string): Promise<void>
  stop(): Promise<void>
  listInputDevices(): Promise<[]>
  readChunk(): Promise<PcmAudioChunk | null>
  requeueChunk(chunk: PcmAudioChunk): void
  push(chunk: PcmAudioChunk): void
}

const audioMocks = vi.hoisted(() => ({
  captures: [] as FakeCapture[],
}))

vi.mock('@/audio/microphone', () => ({
  MicrophoneCapture: class implements FakeCapture {
    options: CaptureOptions
    chunks: PcmAudioChunk[] = []
    waiters: Array<(chunk: PcmAudioChunk | null) => void> = []
    droppedChunks = 0

    constructor(options: CaptureOptions = {}) {
      this.options = options
      audioMocks.captures.push(this)
    }

    async start() {
      this.options.onPermissionChange?.('granted')
      this.options.onStateChange?.('capturing')
    }

    stop = vi.fn(async () => {
      this.options.onStateChange?.('stopped')
      this.waiters.splice(0).forEach((resolve) => resolve(null))
    })

    async listInputDevices() {
      return [] as []
    }

    readChunk() {
      const chunk = this.chunks.shift()
      if (chunk) return Promise.resolve(chunk)
      return new Promise<PcmAudioChunk | null>((resolve) => this.waiters.push(resolve))
    }

    requeueChunk(chunk: PcmAudioChunk) {
      this.chunks.unshift(chunk)
    }

    push(chunk: PcmAudioChunk) {
      const resolve = this.waiters.shift()
      if (resolve) resolve(chunk)
      else this.chunks.push(chunk)
    }
  },
}))

vi.mock('@/services/meetings', () => ({
  meetingsService: {
    stopAudioStream: vi.fn().mockResolvedValue({ status: 'stopped' }),
  },
}))

class MockWebSocket {
  static OPEN = 1
  static instances: MockWebSocket[] = []
  readonly url: string
  readonly protocols: string | string[] | undefined
  readyState = 0
  bufferedAmount = 0
  sent: Array<string | ArrayBuffer> = []
  onopen: ((event: Event) => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null

  constructor(url: string | URL, protocols?: string | string[]) {
    this.url = String(url)
    this.protocols = protocols
    MockWebSocket.instances.push(this)
  }

  open() {
    this.readyState = MockWebSocket.OPEN
    this.onopen?.(new Event('open'))
  }

  emit(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent)
  }

  close() {
    this.readyState = 3
    this.onclose?.(new CloseEvent('close'))
  }

  send(data: string | ArrayBuffer) {
    this.sent.push(data)
  }
}

describe('meeting microphone streaming hook', () => {
  beforeEach(() => {
    audioMocks.captures.length = 0
    MockWebSocket.instances = []
    vi.stubGlobal('WebSocket', MockWebSocket)
    useAuthStore.setState({ accessToken: 'audio.jwt.token' })
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('sends framed PCM16 chunks through the authenticated audio socket', async () => {
    const { result } = renderHook(() => useMeetingAudioCapture('meeting-a'))
    await act(async () => result.current.startCapture())
    expect(result.current.permissionState).toBe('granted')
    expect(result.current.isRecording).toBe(true)

    const socket = MockWebSocket.instances[0]
    expect(socket.url).toContain('/ws/meetings/meeting-a/audio')
    expect(socket.url).not.toContain('audio.jwt.token')
    expect(socket.protocols).toEqual(['meetmind.v1', 'bearer.audio.jwt.token'])
    act(() => {
      socket.open()
      socket.emit({
        type: 'connected', sample_rate: 16000, encoding: 'pcm_s16le',
        transcription_provider: 'whisperlive', transcription_model: 'small',
      })
    })
    expect(result.current.connectionState).toBe('connected')
    expect(result.current.engineState).toBe('ready')
    expect(result.current.engineName).toBe('whisperlive')
    expect(result.current.engineModel).toBe('small')

    const audio = audioMocks.captures[audioMocks.captures.length - 1]
    await waitFor(() => expect(audio.waiters).toHaveLength(1))
    act(() => audio.push({ sequenceNumber: 8, timestampMs: 123456, data: new ArrayBuffer(3200) }))
    await waitFor(() => expect(socket.sent).toHaveLength(2))
    expect(JSON.parse(socket.sent[0] as string)).toEqual(expect.objectContaining({
      type: 'audio_chunk', seq: 8, timestamp_ms: 123456, encoding: 'pcm_s16le',
      sample_rate: 16000, channels: 1, byte_length: 3200,
    }))
    expect(socket.sent[1]).toBeInstanceOf(ArrayBuffer)
    expect((socket.sent[1] as ArrayBuffer).byteLength).toBe(3200)

    await act(async () => result.current.stopCapture())
    expect(audio.stop).toHaveBeenCalledOnce()
    expect(result.current.isRecording).toBe(false)
    expect(meetingsService.stopAudioStream).toHaveBeenCalledWith('meeting-a')
  })

  it('retains capture through socket disconnect and reconnects', async () => {
    vi.useFakeTimers()
    const { result } = renderHook(() => useMeetingAudioCapture('meeting-b'))
    await act(async () => result.current.startCapture())
    const first = MockWebSocket.instances[0]
    act(() => first.close())
    expect(result.current.connectionState).toBe('reconnecting')
    await act(async () => { await vi.advanceTimersByTimeAsync(500) })
    expect(MockWebSocket.instances).toHaveLength(2)
    expect(result.current.isRecording).toBe(true)
    await act(async () => result.current.stopCapture())
  })

  it('reports local model initialization failures without switching providers', async () => {
    const { result } = renderHook(() => useMeetingAudioCapture('meeting-model-error'))
    await act(async () => result.current.startCapture())
    const socket = MockWebSocket.instances[0]
    act(() => {
      socket.open()
      socket.emit({
        type: 'error',
        code: 'TRANSCRIPTION_PROVIDER_UNAVAILABLE',
        message: 'Local WhisperLive model failed to load.',
      })
    })
    expect(result.current.engineState).toBe('error')
    expect(result.current.error).toBe('Local WhisperLive model failed to load.')
    expect(result.current.engineName).toBeNull()
    await act(async () => result.current.stopCapture())
  })

  it('limits unacknowledged socket frames and resumes after backend acknowledgements', async () => {
    const { result } = renderHook(() => useMeetingAudioCapture('meeting-c'))
    await act(async () => result.current.startCapture())
    const socket = MockWebSocket.instances[0]
    act(() => {
      socket.open()
      socket.emit({ type: 'connected' })
    })
    const audio = audioMocks.captures[audioMocks.captures.length - 1]
    for (let sequence = 0; sequence < 11; sequence += 1) {
      act(() => audio.push({ sequenceNumber: sequence, timestampMs: sequence * 100, data: new ArrayBuffer(3200) }))
    }

    await waitFor(() => expect(socket.sent).toHaveLength(20))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(socket.sent).toHaveLength(20)
    act(() => socket.emit({ type: 'ack', seq: 9 }))
    await waitFor(() => expect(socket.sent).toHaveLength(22))
    await act(async () => result.current.stopCapture())
  })
})
