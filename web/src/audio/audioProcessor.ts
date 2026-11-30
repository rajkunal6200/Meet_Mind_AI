import {
  DEFAULT_AUDIO_CHUNK_DURATION_MS,
  PcmAudioChunk,
  TARGET_AUDIO_SAMPLE_RATE,
} from './audioTypes'

export interface PcmProcessorConfig {
  targetSampleRate?: number
  chunkDurationMs?: number
  maxBufferedChunks?: number
}

/** A bounded queue; when overloaded it drops the oldest, stalest audio frame. */
export class BoundedAudioChunkBuffer {
  private readonly chunks: PcmAudioChunk[] = []
  private readonly waiters: Array<(chunk: PcmAudioChunk | null) => void> = []
  private closed = false
  droppedChunks = 0

  constructor(readonly capacity = 30) {
    if (!Number.isInteger(capacity) || capacity < 1) {
      throw new RangeError('Audio chunk buffer capacity must be a positive integer.')
    }
  }

  get size(): number {
    return this.chunks.length
  }

  enqueue(chunk: PcmAudioChunk): boolean {
    if (this.closed) return false
    const waiter = this.waiters.shift()
    if (waiter) {
      waiter(chunk)
      return true
    }
    if (this.chunks.length >= this.capacity) {
      this.chunks.shift()
      this.droppedChunks += 1
    }
    this.chunks.push(chunk)
    return true
  }

  /** Requeue a popped frame if the socket closes between pop and send. */
  requeueFront(chunk: PcmAudioChunk): void {
    if (this.closed) return
    if (this.chunks.length >= this.capacity) {
      this.chunks.pop()
      this.droppedChunks += 1
    }
    this.chunks.unshift(chunk)
  }

  dequeue(): Promise<PcmAudioChunk | null> {
    const chunk = this.chunks.shift()
    if (chunk) return Promise.resolve(chunk)
    if (this.closed) return Promise.resolve(null)
    return new Promise((resolve) => this.waiters.push(resolve))
  }

  close(clear = true): void {
    if (this.closed) return
    this.closed = true
    if (clear) this.chunks.length = 0
    for (const resolve of this.waiters.splice(0)) resolve(null)
  }
}

/** Convert normalized Float32 samples into little-endian signed PCM16. */
export function encodePcm16(samples: ArrayLike<number>): ArrayBuffer {
  const bytes = new ArrayBuffer(samples.length * 2)
  const view = new DataView(bytes)
  for (let index = 0; index < samples.length; index += 1) {
    const sample = Math.max(-1, Math.min(1, samples[index]))
    const pcm = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff)
    view.setInt16(index * 2, pcm, true)
  }
  return bytes
}

/** Linear interpolation helper used to verify the worklet's sample-rate math. */
export function resampleMono(samples: ArrayLike<number>, inputRate: number, targetRate: number): Float32Array {
  if (inputRate <= 0 || targetRate <= 0) throw new RangeError('Sample rates must be positive.')
  if (samples.length < 2) return new Float32Array()
  if (inputRate === targetRate) return Float32Array.from(samples)
  const output: number[] = []
  const step = inputRate / targetRate
  for (let position = 0; position + 1 < samples.length; position += step) {
    const leftIndex = Math.floor(position)
    const fraction = position - leftIndex
    output.push(samples[leftIndex] + (samples[leftIndex + 1] - samples[leftIndex]) * fraction)
  }
  return Float32Array.from(output)
}

const WORKLET_SOURCE = `
class MeetMindPcm16Capture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const config = options.processorOptions || {};
    this.targetRate = config.targetSampleRate || 16000;
    this.chunkSamples = Math.max(1, Math.round(this.targetRate * (config.chunkDurationMs || 100) / 1000));
    this.ratio = sampleRate / this.targetRate;
    this.pending = new Float32Array(0);
    this.position = 0;
    this.output = [];
    this.sequence = 0;
  }

  process(inputs, outputs) {
    const input = inputs[0];
    const output = outputs[0];
    if (output) for (const channel of output) channel.fill(0);
    if (!input || input.length === 0 || input[0].length === 0) return true;

    const inputLength = input[0].length;
    const mono = new Float32Array(inputLength);
    for (let frame = 0; frame < inputLength; frame += 1) {
      let sum = 0;
      for (let channel = 0; channel < input.length; channel += 1) sum += input[channel][frame] || 0;
      mono[frame] = sum / input.length;
    }

    const combined = new Float32Array(this.pending.length + mono.length);
    combined.set(this.pending, 0);
    combined.set(mono, this.pending.length);
    while (this.position + 1 < combined.length) {
      const leftIndex = Math.floor(this.position);
      const fraction = this.position - leftIndex;
      const value = combined[leftIndex] + (combined[leftIndex + 1] - combined[leftIndex]) * fraction;
      this.output.push(Math.max(-1, Math.min(1, value)));
      this.position += this.ratio;
    }

    const keepFrom = Math.min(Math.floor(this.position), Math.max(0, combined.length - 1));
    this.pending = combined.slice(keepFrom);
    this.position -= keepFrom;

    while (this.output.length >= this.chunkSamples) {
      const audio = new ArrayBuffer(this.chunkSamples * 2);
      const view = new DataView(audio);
      for (let index = 0; index < this.chunkSamples; index += 1) {
        const sample = this.output[index];
        const pcm = sample < 0 ? Math.round(sample * 0x8000) : Math.round(sample * 0x7fff);
        view.setInt16(index * 2, pcm, true);
      }
      this.output.splice(0, this.chunkSamples);
      this.port.postMessage({
        sequence_number: this.sequence++,
        audio_time_seconds: currentFrame / sampleRate,
        data: audio,
      }, [audio]);
    }
    return true;
  }
}

registerProcessor('meetmind-pcm16-capture', MeetMindPcm16Capture);
`

export type AudioWorkletNodeFactory = (
  context: AudioContext,
  options: AudioWorkletNodeOptions,
) => AudioWorkletNode

/** Resamples a live MediaStream to mono 16kHz PCM16 outside the UI thread. */
export class PcmAudioProcessor {
  readonly buffer: BoundedAudioChunkBuffer
  private node: AudioWorkletNode | null = null
  private source: MediaStreamAudioSourceNode | null = null
  private inputFilter: BiquadFilterNode | null = null
  private mutedOutput: GainNode | null = null
  private moduleUrl: string | null = null

  constructor(
    private readonly context: AudioContext,
    config: PcmProcessorConfig = {},
    private readonly nodeFactory: AudioWorkletNodeFactory = (audioContext, options) =>
      new AudioWorkletNode(audioContext, 'meetmind-pcm16-capture', options),
  ) {
    this.targetSampleRate = config.targetSampleRate ?? TARGET_AUDIO_SAMPLE_RATE
    this.chunkDurationMs = config.chunkDurationMs ?? DEFAULT_AUDIO_CHUNK_DURATION_MS
    this.buffer = new BoundedAudioChunkBuffer(config.maxBufferedChunks ?? 30)
  }

  readonly targetSampleRate: number
  readonly chunkDurationMs: number

  get droppedChunks(): number {
    return this.buffer.droppedChunks
  }

  async connect(stream: MediaStream): Promise<void> {
    if (!this.context.audioWorklet || typeof AudioWorkletNode === 'undefined') {
      throw new Error('AudioWorklet is not supported in this browser.')
    }
    this.moduleUrl = URL.createObjectURL(new Blob([WORKLET_SOURCE], { type: 'text/javascript' }))
    try {
      await this.context.audioWorklet.addModule(this.moduleUrl)
    } finally {
      URL.revokeObjectURL(this.moduleUrl)
      this.moduleUrl = null
    }

    this.node = this.nodeFactory(this.context, {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      outputChannelCount: [1],
      channelCountMode: 'max',
      processorOptions: {
        targetSampleRate: this.targetSampleRate,
        chunkDurationMs: this.chunkDurationMs,
      },
    })
    this.node.port.onmessage = (message: MessageEvent<{ sequence_number: number; audio_time_seconds: number; data: ArrayBuffer }>) => {
      const frame = message.data
      if (!(frame.data instanceof ArrayBuffer) || frame.data.byteLength === 0) return
      const contextOrigin = Date.now() - this.context.currentTime * 1000
      this.buffer.enqueue({
        sequenceNumber: frame.sequence_number,
        timestampMs: contextOrigin + frame.audio_time_seconds * 1000,
        data: frame.data,
      })
    }

    this.source = this.context.createMediaStreamSource(stream)
    // Filter frequencies that would alias when the worklet downsamples the
    // device rate (commonly 44.1 or 48 kHz) to the 16 kHz transcription rate.
    this.inputFilter = this.context.createBiquadFilter()
    this.inputFilter.type = 'lowpass'
    this.inputFilter.frequency.setValueAtTime(
      Math.min(this.targetSampleRate * 0.45, this.context.sampleRate * 0.45),
      this.context.currentTime,
    )
    this.inputFilter.Q.value = Math.SQRT1_2
    this.mutedOutput = this.context.createGain()
    this.mutedOutput.gain.value = 0
    this.source.connect(this.inputFilter)
    this.inputFilter.connect(this.node)
    this.node.connect(this.mutedOutput)
    this.mutedOutput.connect(this.context.destination)
  }

  readChunk(): Promise<PcmAudioChunk | null> {
    return this.buffer.dequeue()
  }

  stop(): void {
    this.buffer.close()
    if (this.node) {
      this.node.port.onmessage = null
      this.node.port.close()
      this.node.disconnect()
      this.node = null
    }
    this.source?.disconnect()
    this.source = null
    this.inputFilter?.disconnect()
    this.inputFilter = null
    this.mutedOutput?.disconnect()
    this.mutedOutput = null
    if (this.moduleUrl) {
      URL.revokeObjectURL(this.moduleUrl)
      this.moduleUrl = null
    }
  }
}
