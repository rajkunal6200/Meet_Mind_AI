import { act, cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LiveTranscriptPanel } from '@/components/meeting/LiveTranscriptPanel'
import { useMeetingWebSocket } from '@/hooks/useMeetingWebSocket'
import { useAuthStore } from '@/stores/authStore'
import { createMeetingWebSocket } from '@/services/websocket'

class MockWebSocket {
  static instances: MockWebSocket[] = []
  readonly url: string
  readonly protocols: string | string[] | undefined
  readyState = 0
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
    this.readyState = 1
    this.onopen?.(new Event('open'))
  }

  emit(value: unknown) {
    this.onmessage?.({ data: JSON.stringify(value) } as MessageEvent)
  }

  emitRaw(data: string) {
    this.onmessage?.({ data } as MessageEvent)
  }

  fail() {
    this.onerror?.(new Event('error'))
  }

  close() {
    this.readyState = 3
    this.onclose?.(new CloseEvent('close'))
  }
}

function Harness() {
  const live = useMeetingWebSocket('meeting-1', true)
  return (
    <>
      <LiveTranscriptPanel transcripts={live.transcripts} state={live.state} error={live.error} />
      <span data-testid="engine-status">
        {live.providerStatus?.provider ?? 'none'}:{live.providerStatus?.model ?? 'none'}:{live.providerStatus?.state ?? 'none'}
      </span>
    </>
  )
}

function event(type: string, payload: Record<string, unknown>) {
  return {
    type,
    meeting_id: 'meeting-1',
    timestamp: '2026-11-05T10:00:00Z',
    payload,
  }
}

describe('meeting WebSocket hook and transcript panel', () => {
  beforeEach(() => {
    MockWebSocket.instances = []
    vi.stubGlobal('WebSocket', MockWebSocket)
    useAuthStore.setState({ accessToken: 'test.jwt.token' })
    HTMLElement.prototype.scrollIntoView = vi.fn()
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('opens both authenticated channels without placing the token in the URL', () => {
    createMeetingWebSocket('meeting-1', 'status', 'private.jwt.value')
    const socket = MockWebSocket.instances[0]
    expect(socket.url).toContain('/ws/meetings/meeting-1/status')
    expect(socket.url).not.toContain('private.jwt.value')
    expect(socket.protocols).toEqual(['meetmind.v1', 'bearer.private.jwt.value'])
  })

  it('shows connected state, interim and final text, speaker labels, and auto-scrolls', async () => {
    render(<Harness />)
    const [transcription, status] = MockWebSocket.instances
    act(() => {
      transcription.open()
      status.open()
    })
    expect(await screen.findByLabelText('WebSocket connected')).toBeInTheDocument()

    act(() => transcription.emit(event('transcription.interim', {
      stream_id: 'stream-1', transcript_text: 'Good morning', is_final: false,
      speaker_id: 'speaker-2', start_timestamp: 12.4,
    })))
    expect(await screen.findByText('Good morning')).toBeInTheDocument()
    expect(screen.getByText('Speaker speaker-2')).toBeInTheDocument()
    expect(screen.getByText('Interim')).toBeInTheDocument()

    act(() => transcription.emit(event('transcription.final', {
      stream_id: 'stream-1', transcript_text: 'Good morning everyone', is_final: true,
      speaker_id: 'speaker-2', start_timestamp: 12.4,
    })))
    expect(await screen.findByText('Good morning everyone')).toBeInTheDocument()
    expect(screen.getByText('Final')).toBeInTheDocument()
    await waitFor(() => expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalled())
  })

  it('shows reconnecting state and reconnects with a bounded delay', async () => {
    vi.useFakeTimers()
    render(<Harness />)
    const [first] = MockWebSocket.instances
    act(() => first.close())
    expect(screen.getByLabelText('WebSocket reconnecting')).toBeInTheDocument()
    await act(async () => {
      await vi.advanceTimersByTimeAsync(500)
    })
    expect(MockWebSocket.instances).toHaveLength(3)
    expect(MockWebSocket.instances[2].url).toContain('/transcription')
  })

  it('tracks the selected local transcription engine and model state', () => {
    render(<Harness />)
    const [, status] = MockWebSocket.instances
    act(() => status.emit(event('provider.status', {
      provider: 'whisperlive', model: 'small', connected: true,
      transcription_state: 'ready', error: null,
    })))
    expect(screen.getByTestId('engine-status')).toHaveTextContent('whisperlive:small:ready')
  })

  it('reports socket errors and malformed server events to the user', async () => {
    render(<Harness />)
    const [transcription] = MockWebSocket.instances
    act(() => transcription.fail())
    expect(await screen.findByRole('alert')).toHaveTextContent('Live meeting connection encountered an error.')

    act(() => transcription.emitRaw('{invalid-json'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Received an invalid live meeting event.')
    expect(screen.queryByText('anything')).not.toBeInTheDocument()
  })
})
