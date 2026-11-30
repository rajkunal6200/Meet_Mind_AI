/**
 * Shared TypeScript types for the MeetMind AI frontend.
 */

// ── Authentication & User ───────────────────────────────────────────────────

export interface User {
  id: string
  email: string
  full_name: string | null
  is_active: boolean
  is_verified: boolean
  created_at: string
}

export interface AuthTokens {
  access_token: string
  refresh_token: string
  token_type: string
  expires_in: number
}

export type TokenResponse = AuthTokens

export interface AuthResponse extends AuthTokens {
  user: User
}

export interface RegisterPayload {
  name: string
  email: string
  password: string
  confirm_password: string
}

export interface LoginPayload {
  email: string
  password: string
}

export interface PasswordResetRequestResponse {
  message: string
  reset_url: string | null
}

export interface PasswordResetConfirmPayload {
  token: string
  password: string
  confirm_password: string
}

export interface PasswordResetConfirmResponse {
  message: string
}

export interface RefreshTokenPayload {
  refresh_token: string
}

export interface LogoutPayload {
  refresh_token: string
}

// ── API Health & Status ─────────────────────────────────────────────────────

export type ServiceStatus = 'healthy' | 'unhealthy' | 'unknown'
export type AppStatus = 'healthy' | 'degraded' | 'unhealthy'
export type Environment = 'development' | 'staging' | 'production'

export interface ServiceInfo {
  status: ServiceStatus
  message: string
}

export interface HealthCheckResponse {
  status: AppStatus
  version: string
  environment: Environment
  services: {
    database: ServiceInfo
    cache: ServiceInfo
    [key: string]: ServiceInfo
  }
}

// ── API Error ─────────────────────────────────────────────────────────────────

export interface ApiError {
  message: string
  code?: string
  details?: Record<string, unknown>
}

// ── Integrations ─────────────────────────────────────────────────────────────

export interface ProviderCatalogItem {
  id: string
  name: string
  platform: string
  is_mock: boolean
  is_connected: boolean
  connected_account_email: string | null
}

export interface ConnectResponse {
  authorization_url: string
  state: string
  provider: string
}

export interface DisconnectResponse {
  message: string
  provider: string
}

// ── Meetings ─────────────────────────────────────────────────────────────────

export interface ParticipantResponse {
  id: string
  display_name: string
  email: string | null
  role: string
  joined_at: string
  left_at: string | null
  is_speaking: boolean
}

export interface SessionResponse {
  id: string
  session_status: string
  started_at: string | null
  ended_at: string | null
  provider_session_id: string | null
  error_message: string | null
}

export interface Meeting {
  id: string
  title: string
  platform: string
  status: string
  external_meeting_id: string | null
  meeting_url: string | null
  started_at: string | null
  ended_at: string | null
  created_at: string
  participants_count: number
}

export interface MeetingDetail extends Meeting {
  participants: ParticipantResponse[]
  sessions: SessionResponse[]
}

export interface CreateMeetingPayload {
  title: string
  platform?: string
  external_meeting_id?: string | null
  meeting_url?: string | null
}

export interface ConnectMeetingResponse {
  status: string
  is_connected: boolean
  session_id: string | null
  started_at: string | null
  details: Record<string, unknown>
}

export interface MeetingStatusResponse {
  meeting_id: string
  status: string
  is_connected: boolean
  session_id: string | null
  active_participants_count: number
  started_at: string | null
  ended_at: string | null
}

export interface SimulateParticipantPayload {
  display_name: string
  email?: string
  role?: string
}

export interface MeetingAssistantCitation {
  id: string
  speaker: string | null
  text: string
  start: number
  end: number
}

export interface MeetingAssistantAnswer {
  answer: string
  sources: string[]
  citations: MeetingAssistantCitation[]
}

