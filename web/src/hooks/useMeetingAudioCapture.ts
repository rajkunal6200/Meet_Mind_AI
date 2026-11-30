import { useCallback, useEffect, useRef, useState } from 'react'
import { MicrophoneCapture } from '@/audio/microphone'
import { AudioCaptureError, type AudioCaptureErrorCode } from '@/audio/audioTypes'
import type { AudioInputDevice, MicrophoneCaptureState, MicrophonePermissionState, PcmAudioChunk } from '@/audio/audioTypes'
import { TARGET_AUDIO_CHANNELS, TARGET_AUDIO_SAMPLE_RATE } from '@/audio/audioTypes'
import { createMeetingWebSocket } from '@/services/websocket'
import { meetingsService } from '@/services/meetings'
import { useAuthStore } from '@/stores/authStore'

export type AudioSocketState = 'disconnected' | 'connecting' | 'connected' | 'reconnecting' | 'error'
export type TranscriptionEngineState = 'inactive' | 'loading' | 'ready' | 'reconnecting' | 'error'
export type MeetingAudioSource = 'microphone' | 'browser_tab'

const MAX_SOCKET_BUFFERED_BYTES = 64 * 1024
const MAX_UNACKNOWLEDGED_AUDIO_CHUNKS = 10
const SEND_RETRY_DELAY_MS = 25

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

export function useMeetingAudioCapture(meetingId: string | undefined) {
  const accessToken = useAuthStore((state) => state.accessToken)
  const [captureState, setCaptureState] = useState<MicrophoneCaptureState>('idle')
  const [permissionState, setPermissionState] = useState<MicrophonePermissionState>('unknown')
  const [connectionState, setConnectionState] = useState<AudioSocketState>('disconnected')
  const [engineState, setEngineState] = useState<TranscriptionEngineState>('inactive')
  const [engineName, setEngineName] = useState<string | null>(null)
  const [engineModel, setEngineModel] = useState<string | null>(null)
  const [devices, setDevices] = useState<AudioInputDevice[]>([])
  const [selectedDeviceId, setSelectedDeviceId] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [droppedChunks, setDroppedChunks] = useState(0)
  const [lastAcknowledgedSequence, setLastAcknowledgedSequence] = useState<number | null>(null)

  const captureRef = useRef<MicrophoneCapture | null>(null)
  const socketRef = useRef<WebSocket | null>(null)
  const readySocketRef = useRef<WebSocket | null>(null)
  const reconnectTimerRef = useRef<number | null>(null)
  const shouldStreamRef = useRef(false)
  const senderRunningRef = useRef(false)
  const streamStartedRef = useRef(false)
  const lastSentSequenceRef = useRef(-1)
  const lastAckSequenceRef = useRef(-1)
  const languageRef = useRef('auto')

  const refreshDevices = useCallback(async () => {
    try {
      const capture = captureRef.current ?? new MicrophoneCapture()
      const nextDevices = await capture.listInputDevices()
      setDevices(nextDevices)
      if (selectedDeviceId && !nextDevices.some((device) => device.deviceId === selectedDeviceId)) {
        setSelectedDeviceId('')
      }
    } catch {
      setDevices([])
    }
  }, [selectedDeviceId])

  useEffect(() => {
    void refreshDevices()
    const mediaDevices = globalThis.navigator?.mediaDevices
    const onDeviceChange = () => void refreshDevices()
    mediaDevices?.addEventListener?.('devicechange', onDeviceChange)
    return () => mediaDevices?.removeEventListener?.('devicechange', onDeviceChange)
  }, [refreshDevices])

  const startSenderLoop = useCallback(() => {
    if (senderRunningRef.current) return
    senderRunningRef.current = true

    void (async () => {
      try {
        while (shouldStreamRef.current) {
          const capture = captureRef.current
          const socket = socketRef.current
          if (!capture || !socket || socket !== readySocketRef.current || socket.readyState !== WebSocket.OPEN) {
            await wait(SEND_RETRY_DELAY_MS)
            continue
          }
          if (socket.bufferedAmount > MAX_SOCKET_BUFFERED_BYTES) {
            await wait(SEND_RETRY_DELAY_MS)
            continue
          }
          if (lastSentSequenceRef.current - lastAckSequenceRef.current >= MAX_UNACKNOWLEDGED_AUDIO_CHUNKS) {
            await wait(SEND_RETRY_DELAY_MS)
            continue
          }

          const chunk = await capture.readChunk()
          if (!chunk) break
          setDroppedChunks(capture.droppedChunks)
          if (
            socket !== socketRef.current || socket !== readySocketRef.current ||
            socket.readyState !== WebSocket.OPEN
          ) {
            capture.requeueChunk(chunk)
            continue
          }

          try {
            sendPcmChunk(socket, chunk)
            lastSentSequenceRef.current = chunk.sequenceNumber
          } catch {
            capture.requeueChunk(chunk)
            setError('Audio connection was interrupted. Reconnecting…')
            socket.close()
          }
        }
      } finally {
        senderRunningRef.current = false
      }
    })()
  }, [])

  const openAudioSocket = useCallback((attempt = 0) => {
    if (!shouldStreamRef.current || !meetingId || !accessToken) return
    setConnectionState(attempt ? 'reconnecting' : 'connecting')
    let socket: WebSocket
    try {
      socket = createMeetingWebSocket(meetingId, 'audio', accessToken, { language: languageRef.current })
    } catch {
      setConnectionState('error')
      setError('Could not open the audio connection.')
      return
    }
    socketRef.current = socket

    socket.onopen = () => {
      if (socketRef.current !== socket) return
      streamStartedRef.current = true
      setConnectionState('connecting')
      setEngineState(attempt ? 'reconnecting' : 'loading')
      setError(null)
    }
    socket.onmessage = (message) => {
      if (socketRef.current !== socket) return
      try {
        const payload = JSON.parse(String(message.data)) as Record<string, unknown>
        if (payload.type === 'connected') {
          streamStartedRef.current = true
          readySocketRef.current = socket
          if (typeof payload.transcription_provider === 'string') {
            setEngineName(payload.transcription_provider)
          }
          if (typeof payload.transcription_model === 'string') {
            setEngineModel(payload.transcription_model)
          }
          setEngineState('ready')
          setConnectionState('connected')
          setError(null)
          startSenderLoop()
        } else if (payload.type === 'ack' && typeof payload.seq === 'number') {
          lastAckSequenceRef.current = Math.max(lastAckSequenceRef.current, payload.seq)
          setLastAcknowledgedSequence(payload.seq)
          const capture = captureRef.current
          if (capture) setDroppedChunks(capture.droppedChunks)
        } else if (payload.type === 'error') {
          setError(typeof payload.message === 'string' ? payload.message : 'Audio ingestion reported an error.')
          setEngineState('error')
        }
      } catch {
        setError('Received an invalid audio connection message.')
      }
    }
    socket.onerror = () => {
      setConnectionState('error')
      setEngineState('error')
      setError('Audio connection encountered an error; reconnecting.')
    }
    socket.onclose = () => {
      if (socketRef.current === socket) socketRef.current = null
      if (readySocketRef.current === socket) readySocketRef.current = null
      if (!shouldStreamRef.current) return
      setConnectionState('reconnecting')
      setEngineState('reconnecting')
      const nextAttempt = Math.min(attempt + 1, 10)
      const delay = Math.min(500 * (2 ** (nextAttempt - 1)), 15_000)
      if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = window.setTimeout(() => openAudioSocket(nextAttempt), delay)
    }
  }, [accessToken, meetingId, startSenderLoop])

  const startCapture = useCallback(async (
    deviceId = selectedDeviceId,
    source: MeetingAudioSource = 'microphone',
    language = 'auto',
  ) => {
    if (!meetingId || !accessToken) {
      setError('Sign in before starting microphone capture.')
      setConnectionState('error')
      return
    }
    if (shouldStreamRef.current) return
    if (language.toLowerCase() !== 'auto' && !/^[a-z]{2,3}(?:[-_][a-z0-9]{2,8})*$/i.test(language.trim())) {
      setError('Enter “auto” or a valid language code such as en, hi, or pt-BR.')
      setConnectionState('error')
      return
    }

    setError(null)
    setEngineName(null)
    setEngineModel(null)
    setEngineState('loading')
    setLastAcknowledgedSequence(null)
    setDroppedChunks(0)
    languageRef.current = language
    lastSentSequenceRef.current = -1
    lastAckSequenceRef.current = -1
    const capture = new MicrophoneCapture({
      onStateChange: setCaptureState,
      onPermissionChange: setPermissionState,
      onCaptureEnded: () => {
        if (!shouldStreamRef.current) return
        shouldStreamRef.current = false
        captureRef.current = null
        setError(null)
        setConnectionState('disconnected')
        setEngineState('inactive')
        readySocketRef.current = null
        const socket = socketRef.current
        socketRef.current = null
        socket?.close()
        if (meetingId && streamStartedRef.current) {
          streamStartedRef.current = false
          void meetingsService.stopAudioStream(meetingId).catch(() => {
            setError('Capture ended, but the server audio stream could not be confirmed stopped.')
          })
        }
      },
      onError: (captureError) => {
        setError(captureError.message)
        if (captureError.code === 'device_disconnected') {
          shouldStreamRef.current = false
          setConnectionState('error')
          socketRef.current?.close()
          void meetingsService.stopAudioStream(meetingId).catch(() => undefined)
        }
      },
    })
    captureRef.current = capture
    try {
      // Permission is requested only from this explicit user initiated action.
      if (source === 'browser_tab') await capture.startTabAudio()
      else await capture.start(deviceId || undefined)
      await refreshDevices()
      shouldStreamRef.current = true
      openAudioSocket(0)
    } catch (caught) {
      const message = caught instanceof AudioCaptureError
        ? caught.message
        : 'Audio capture could not be started.'
      setError(message)
      setConnectionState('disconnected')
      setEngineState('inactive')
    }
  }, [accessToken, meetingId, openAudioSocket, refreshDevices, selectedDeviceId, startSenderLoop])

  const stopCapture = useCallback(async () => {
    shouldStreamRef.current = false
    readySocketRef.current = null
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = null
    }
    const capture = captureRef.current
    captureRef.current = null
    const dropped = capture?.droppedChunks ?? 0
    await capture?.stop()
    const socket = socketRef.current
    socketRef.current = null
    socket?.close()
    setDroppedChunks(dropped)
    setConnectionState('disconnected')
    setEngineState('inactive')
    if (meetingId && streamStartedRef.current) {
      streamStartedRef.current = false
      try {
        await meetingsService.stopAudioStream(meetingId)
      } catch {
        setError('Microphone stopped, but the server audio stream could not be confirmed stopped.')
      }
    }
  }, [meetingId])

  useEffect(() => () => {
    shouldStreamRef.current = false
    if (reconnectTimerRef.current !== null) window.clearTimeout(reconnectTimerRef.current)
    socketRef.current?.close()
    const capture = captureRef.current
    captureRef.current = null
    void capture?.stop()
    if (meetingId && streamStartedRef.current) {
      streamStartedRef.current = false
      void meetingsService.stopAudioStream(meetingId).catch(() => undefined)
    }
  }, [meetingId])

  return {
    captureState,
    permissionState,
    connectionState,
    engineState,
    engineName,
    engineModel,
    devices,
    selectedDeviceId,
    setSelectedDeviceId,
    error,
    droppedChunks,
    lastAcknowledgedSequence,
    isRecording: captureState === 'capturing',
    startCapture,
    stopCapture,
    refreshDevices,
  }
}

function sendPcmChunk(socket: WebSocket, chunk: PcmAudioChunk): void {
  socket.send(JSON.stringify({
    type: 'audio_chunk',
    seq: chunk.sequenceNumber,
    timestamp_ms: chunk.timestampMs,
    encoding: 'pcm_s16le',
    sample_rate: TARGET_AUDIO_SAMPLE_RATE,
    channels: TARGET_AUDIO_CHANNELS,
    byte_length: chunk.data.byteLength,
  }))
  socket.send(chunk.data)
}

export function audioErrorMessage(code: AudioCaptureErrorCode): string {
  switch (code) {
    case 'permission_denied': return 'Microphone permission was denied.'
    case 'device_disconnected': return 'The selected microphone was disconnected.'
    case 'device_not_found': return 'No microphone device was found.'
    case 'device_unavailable': return 'The microphone is unavailable or already in use.'
    default: return 'Audio capture could not be started.'
  }
}
