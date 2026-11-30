import { config } from '@/config'

export type MeetingSocketChannel = 'audio' | 'transcription' | 'status'

/** Create an authenticated meeting socket without placing the JWT in a URL. */
export function createMeetingWebSocket(
  meetingId: string,
  channel: MeetingSocketChannel,
  accessToken: string,
  options?: { language?: string },
): WebSocket {
  const base = new URL(config.apiBaseUrl)
  const scheme = base.protocol === 'https:' ? 'wss:' : 'ws:'
  const socketUrl = new URL(`${scheme}//${base.host}/ws/meetings/${encodeURIComponent(meetingId)}/${channel}`)
  if (channel === 'audio' && options?.language) socketUrl.searchParams.set('language', options.language)
  return new WebSocket(socketUrl.toString(), ['meetmind.v1', `bearer.${accessToken}`])
}
