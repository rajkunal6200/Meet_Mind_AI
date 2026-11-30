/**
 * Meetings API Service.
 * Interacts with /api/v1/meetings endpoints.
 */

import apiClient from './apiClient'
import type {
  ConnectMeetingResponse,
  CreateMeetingPayload,
  Meeting,
  MeetingAssistantAnswer,
  MeetingDetail,
  MeetingStatusResponse,
  ParticipantResponse,
  SimulateParticipantPayload,
} from '@/types'

export const meetingsService = {
  /**
   * List all meetings for current user.
   */
  listMeetings: async (): Promise<Meeting[]> => {
    const { data } = await apiClient.get<Meeting[]>('/api/v1/meetings')
    return data
  },

  /**
   * Get single meeting details with participants and sessions.
   */
  getMeeting: async (meetingId: string): Promise<MeetingDetail> => {
    const { data } = await apiClient.get<MeetingDetail>(`/api/v1/meetings/${meetingId}`)
    return data
  },

  deleteMeeting: async (meetingId: string): Promise<void> => {
    await apiClient.delete(`/api/v1/meetings/${meetingId}`)
  },

  /**
   * Create a new meeting (Mock or external platform).
   */
  createMeeting: async (payload: CreateMeetingPayload): Promise<Meeting> => {
    const { data } = await apiClient.post<Meeting>('/api/v1/meetings', payload)
    return data
  },

  /**
   * Connect to meeting and begin streaming session.
   */
  connectMeeting: async (meetingId: string): Promise<ConnectMeetingResponse> => {
    const { data } = await apiClient.post<ConnectMeetingResponse>(
      `/api/v1/meetings/${meetingId}/connect`
    )
    return data
  },

  /**
   * Disconnect from meeting and conclude session.
   */
  disconnectMeeting: async (meetingId: string): Promise<ConnectMeetingResponse> => {
    const { data } = await apiClient.post<ConnectMeetingResponse>(
      `/api/v1/meetings/${meetingId}/disconnect`
    )
    return data
  },

  /** Start the meeting's authenticated audio ingestion pipeline. */
  startAudioStream: async (meetingId: string, provider: 'local' | 'mock' | 'deepgram' = 'local') => {
    const { data } = await apiClient.post(`/api/v1/meetings/${meetingId}/audio/start`, { provider })
    return data
  },

  /** Gracefully stop audio ingestion and its transcription provider. */
  stopAudioStream: async (meetingId: string) => {
    const { data } = await apiClient.post(`/api/v1/meetings/${meetingId}/audio/stop`)
    return data
  },

  /** Ask the configured cloud assistant to answer from transcript evidence. */
  askAssistant: async (meetingId: string, question: string, minutes?: string, answerLanguage = 'auto'): Promise<MeetingAssistantAnswer> => {
    const { data } = await apiClient.post<MeetingAssistantAnswer>(
      `/api/v1/meetings/${meetingId}/assistant`,
      { question, answer_language: answerLanguage },
      {
        params: { minutes: minutes || undefined },
        timeout: 130_000,
      },
    )
    return data
  },

  /**
   * Query real-time connection status and active participant count.
   */
  getMeetingStatus: async (meetingId: string): Promise<MeetingStatusResponse> => {
    const { data } = await apiClient.get<MeetingStatusResponse>(
      `/api/v1/meetings/${meetingId}/status`
    )
    return data
  },

  /**
   * Simulate participant joining (Mock meetings).
   */
  simulateJoin: async (
    meetingId: string,
    payload: SimulateParticipantPayload
  ): Promise<ParticipantResponse> => {
    const { data } = await apiClient.post<ParticipantResponse>(
      `/api/v1/meetings/${meetingId}/simulate/join`,
      payload
    )
    return data
  },

  /**
   * Simulate participant leaving (Mock meetings).
   */
  simulateLeave: async (
    meetingId: string,
    displayName: string
  ): Promise<{ message: string }> => {
    const { data } = await apiClient.post<{ message: string }>(
      `/api/v1/meetings/${meetingId}/simulate/leave?display_name=${encodeURIComponent(displayName)}`
    )
    return data
  },
}
