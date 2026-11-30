import { useCallback, useEffect, useRef, useState } from 'react'
import { useAuthStore } from '@/stores/authStore'
import { createMeetingWebSocket, type MeetingSocketChannel } from '@/services/websocket'

export interface MeetingSocketEvent {
  type: string
  meeting_id: string
  timestamp: string
  payload: Record<string, unknown>
}

export interface LiveTranscript {
  stream_id?: string
  transcript_text: string
  is_final: boolean
  speaker_id?: string | number | null
  start_timestamp?: number
  end_timestamp?: number
  confidence?: number
  provider?: string
  event_timestamp: string
}

export interface MeetingProviderStatus {
  provider: string | null
  model: string | null
  connected: boolean
  state: string
  error: string | null
}

export type MeetingSocketState = 'disconnected' | 'connecting' | 'connected' | 'reconnecting' | 'error'

const CHANNELS: MeetingSocketChannel[] = ['transcription', 'status']
const MAX_TRANSCRIPTS = 250

function isEvent(value: unknown, meetingId: string): value is MeetingSocketEvent {
  if (!value || typeof value !== 'object') return false
  const event = value as Partial<MeetingSocketEvent>
  return typeof event.type === 'string' && event.meeting_id === meetingId &&
    typeof event.timestamp === 'string' && Boolean(event.payload && typeof event.payload === 'object')
}

export function useMeetingWebSocket(meetingId: string | undefined, enabled: boolean) {
  const accessToken = useAuthStore((state) => state.accessToken)
  const [state, setState] = useState<MeetingSocketState>('disconnected')
  const [events, setEvents] = useState<MeetingSocketEvent[]>([])
  const [transcripts, setTranscripts] = useState<LiveTranscript[]>([])
  const [providerStatus, setProviderStatus] = useState<MeetingProviderStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const retryTimers = useRef<Partial<Record<MeetingSocketChannel, ReturnType<typeof setTimeout>>>>({})
  const retryCounts = useRef<Partial<Record<MeetingSocketChannel, number>>>({})
  const sockets = useRef<Partial<Record<MeetingSocketChannel, WebSocket>>>({})
  const openChannels = useRef(new Set<MeetingSocketChannel>())
  const stopped = useRef(false)

  const handleEvent = useCallback((event: MeetingSocketEvent) => {
    setEvents((previous) => [...previous.slice(-MAX_TRANSCRIPTS + 1), event])
    if (event.type === 'provider.status') {
      const payload = event.payload
      setProviderStatus({
        provider: typeof payload.provider === 'string' ? payload.provider : null,
        model: typeof payload.model === 'string' ? payload.model : null,
        connected: payload.connected === true,
        state: typeof payload.transcription_state === 'string' ? payload.transcription_state : 'unknown',
        error: typeof payload.error === 'string' ? payload.error : null,
      })
      return
    }
    if (event.type !== 'transcription.interim' && event.type !== 'transcription.final') return
    const payload = event.payload
    if (typeof payload.transcript_text !== 'string') return
    setTranscripts((previous) => {
      const transcript: LiveTranscript = {
        stream_id: typeof payload.stream_id === 'string' ? payload.stream_id : undefined,
        transcript_text: payload.transcript_text as string,
        is_final: event.type === 'transcription.final',
        speaker_id: typeof payload.speaker_id === 'string' || typeof payload.speaker_id === 'number'
          ? payload.speaker_id : null,
        start_timestamp: typeof payload.start_timestamp === 'number' ? payload.start_timestamp : undefined,
        end_timestamp: typeof payload.end_timestamp === 'number' ? payload.end_timestamp : undefined,
        confidence: typeof payload.confidence === 'number' ? payload.confidence : undefined,
        provider: typeof payload.provider === 'string' ? payload.provider : undefined,
        event_timestamp: event.timestamp,
      }
      const matchingInterim = previous.findIndex((item) =>
        !item.is_final && item.stream_id === transcript.stream_id,
      )
      if (!transcript.is_final && matchingInterim >= 0) {
        const updated = [...previous]
        updated[matchingInterim] = transcript
        return updated
      }
      const retained = transcript.is_final
        ? previous.filter((item) => item.is_final || item.stream_id !== transcript.stream_id)
        : previous
      return [...retained.slice(-MAX_TRANSCRIPTS + 1), transcript]
    })
  }, [])

  useEffect(() => {
    stopped.current = false
    if (!enabled || !meetingId || !accessToken) {
      setState('disconnected')
      setEvents([])
      setTranscripts([])
      setProviderStatus(null)
      setError(null)
      return
    }

    openChannels.current.clear()
    retryCounts.current = {}
    setState('connecting')
    setError(null)
    setProviderStatus(null)

    const connect = (channel: MeetingSocketChannel) => {
      if (stopped.current) return
      let socket: WebSocket
      try {
        socket = createMeetingWebSocket(meetingId, channel, accessToken)
      } catch {
        setError('Unable to create the live meeting connection.')
        setState('error')
        return
      }
      sockets.current[channel] = socket

      socket.onopen = () => {
        retryCounts.current[channel] = 0
        openChannels.current.add(channel)
        setState(openChannels.current.size === CHANNELS.length ? 'connected' : 'connecting')
        setError(null)
      }
      socket.onmessage = (message) => {
        try {
          const parsed: unknown = JSON.parse(String(message.data))
          if (isEvent(parsed, meetingId)) handleEvent(parsed)
        } catch {
          setError('Received an invalid live meeting event.')
        }
      }
      socket.onerror = () => {
        setError('Live meeting connection encountered an error.')
        setState('error')
      }
      socket.onclose = () => {
        openChannels.current.delete(channel)
        if (sockets.current[channel] === socket) delete sockets.current[channel]
        if (stopped.current) return
        setState('reconnecting')
        const attempt = retryCounts.current[channel] ?? 0
        const delay = Math.min(500 * (2 ** attempt), 15_000)
        retryCounts.current[channel] = attempt + 1
        retryTimers.current[channel] = setTimeout(() => connect(channel), delay)
      }
    }

    CHANNELS.forEach(connect)
    return () => {
      stopped.current = true
      Object.values(retryTimers.current).forEach((timer) => timer && clearTimeout(timer))
      retryTimers.current = {}
      Object.values(sockets.current).forEach((socket) => socket?.close())
      sockets.current = {}
      openChannels.current.clear()
    }
  }, [accessToken, enabled, handleEvent, meetingId])

  return { state, events, transcripts, providerStatus, error }
}
