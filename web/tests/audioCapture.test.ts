import { afterEach, describe, expect, it, vi } from 'vitest'
import { BoundedAudioChunkBuffer, encodePcm16, resampleMono } from '@/audio/audioProcessor'
import { MicrophoneCapture } from '@/audio/microphone'
import type { PcmAudioChunk } from '@/audio/audioTypes'
import type { PcmAudioProcessor } from '@/audio/audioProcessor'

function pcmChunk(sequenceNumber: number): PcmAudioChunk {
  return { sequenceNumber, timestampMs: 1234 + sequenceNumber, data: new ArrayBuffer(3200) }
}

function fakeTrack() {
  const listeners = new Map<string, EventListener>()
  return {
    stop: vi.fn(),
    addEventListener: vi.fn((type: string, listener: EventListener) => listeners.set(type, listener)),
    removeEventListener: vi.fn((type: string) => listeners.delete(type)),
    end: () => listeners.get('ended')?.(new Event('ended')),
  }
}

function fakeContext() {
  const source = { connect: vi.fn(), disconnect: vi.fn() }
  const context = {
    audioWorklet: { addModule: vi.fn().mockResolvedValue(undefined) },
    currentTime: 0,
    state: 'running',
    sampleRate: 48_000,
    destination: {},
    resume: vi.fn().mockResolvedValue(undefined),
    close: vi.fn(async () => { context.state = 'closed' }),
  }
  return { context: context as unknown as AudioContext, source }
}

function fakeProcessor() {
  const buffer = new BoundedAudioChunkBuffer(4)
  const processor = {
    connect: vi.fn().mockResolvedValue(undefined),
    readChunk: () => buffer.dequeue(),
    requeueChunk: (chunk: PcmAudioChunk) => buffer.requeueFront(chunk),
    stop: () => buffer.close(),
    get droppedChunks() { return buffer.droppedChunks },
    buffer,
  } as unknown as PcmAudioProcessor
  return processor
}

describe('browser microphone audio foundation', () => {
  afterEach(() => vi.restoreAllMocks())

  it('encodes little-endian signed PCM16 and resamples 48kHz mono to 16kHz', () => {
    const pcm = encodePcm16([-1, -0.5, 0, 0.5, 1])
    const view = new DataView(pcm)
    expect([0, 1, 2, 3, 4].map((i) => view.getInt16(i * 2, true))).toEqual([
      -32768, -16384, 0, 16384, 32767,
    ])
    expect(pcm.byteLength).toBe(10)

    const resampled = resampleMono(new Float32Array(480).fill(0.25), 48_000, 16_000)
    expect(resampled).toHaveLength(160)
    expect([...resampled].every((sample) => sample === 0.25)).toBe(true)
  })

  it('bounds queued audio and drops the oldest frame on overflow', async () => {
    const buffer = new BoundedAudioChunkBuffer(2)
    buffer.enqueue(pcmChunk(1))
    buffer.enqueue(pcmChunk(2))
    buffer.enqueue(pcmChunk(3))
    expect(buffer.size).toBe(2)
    expect(buffer.droppedChunks).toBe(1)
    expect((await buffer.dequeue())?.sequenceNumber).toBe(2)
    expect((await buffer.dequeue())?.sequenceNumber).toBe(3)
    buffer.close()
    expect(await buffer.dequeue()).toBeNull()
  })

  it('requests permission explicitly, starts capture, and releases tracks and context on stop', async () => {
    const track = fakeTrack()
    const stream = {
      getAudioTracks: () => [track],
      getTracks: () => [track],
    } as unknown as MediaStream
    const mediaDevices = {
      getUserMedia: vi.fn().mockResolvedValue(stream),
      enumerateDevices: vi.fn().mockResolvedValue([
        { kind: 'audioinput', deviceId: 'mic-1', label: 'USB Microphone' },
      ]),
    } as unknown as MediaDevices
    const { context } = fakeContext()
    const processor = fakeProcessor()
    const capture = new MicrophoneCapture({
      mediaDevices,
      createAudioContext: () => context,
      createProcessor: () => processor,
    })

    await capture.start('mic-1')
    expect(mediaDevices.getUserMedia).toHaveBeenCalledWith(expect.objectContaining({
      audio: expect.objectContaining({ deviceId: { exact: 'mic-1' }, echoCancellation: true }),
      video: false,
    }))
    expect(capture.permissionState).toBe('granted')
    expect(capture.state).toBe('capturing')
    expect(await capture.listInputDevices()).toEqual([{ deviceId: 'mic-1', label: 'USB Microphone' }])

    await capture.stop()
    expect(track.stop).toHaveBeenCalledOnce()
    expect(context.close).toHaveBeenCalledOnce()
    expect(capture.state).toBe('stopped')
  })

  it('reports permission denial without retaining an audio stream', async () => {
    const denied = Object.assign(new Error('denied'), { name: 'NotAllowedError' })
    const capture = new MicrophoneCapture({
      mediaDevices: { getUserMedia: vi.fn().mockRejectedValue(denied) } as unknown as MediaDevices,
    })
    await expect(capture.start()).rejects.toMatchObject({ code: 'permission_denied' })
    expect(capture.permissionState).toBe('denied')
    expect(capture.state).toBe('error')
  })

  it('stops and reports capture when the microphone device ends unexpectedly', async () => {
    const track = fakeTrack()
    const stream = { getAudioTracks: () => [track], getTracks: () => [track] } as unknown as MediaStream
    const mediaDevices = { getUserMedia: vi.fn().mockResolvedValue(stream) } as unknown as MediaDevices
    const { context } = fakeContext()
    const errorHandler = vi.fn()
    const capture = new MicrophoneCapture({
      mediaDevices,
      createAudioContext: () => context,
      createProcessor: () => fakeProcessor(),
      onError: errorHandler,
    })
    await capture.start()
    track.end()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(capture.state).toBe('error')
    expect(errorHandler).toHaveBeenCalledWith(expect.objectContaining({ code: 'device_disconnected' }))
    expect(track.stop).toHaveBeenCalledOnce()
    expect(context.close).toHaveBeenCalledOnce()
  })
})
