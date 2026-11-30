/**
 * Authentication API Service.
 * Interacts with /api/v1/auth endpoints.
 */

import apiClient from './apiClient'
import type {
  AuthResponse,
  LoginPayload,
  PasswordResetConfirmPayload,
  PasswordResetConfirmResponse,
  PasswordResetRequestResponse,
  RegisterPayload,
  TokenResponse,
  User,
} from '@/types'

export const authService = {
  /**
   * Register a new user account.
   */
  register: async (payload: RegisterPayload): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/api/v1/auth/register', payload)
    return data
  },

  /**
   * Login with email and password.
   */
  login: async (payload: LoginPayload): Promise<AuthResponse> => {
    const { data } = await apiClient.post<AuthResponse>('/api/v1/auth/login', payload)
    return data
  },

  requestPasswordReset: async (email: string): Promise<PasswordResetRequestResponse> => {
    const { data } = await apiClient.post<PasswordResetRequestResponse>(
      '/api/v1/auth/password-reset/request',
      { email },
    )
    return data
  },

  confirmPasswordReset: async (payload: PasswordResetConfirmPayload): Promise<PasswordResetConfirmResponse> => {
    const { data } = await apiClient.post<PasswordResetConfirmResponse>(
      '/api/v1/auth/password-reset/confirm',
      payload,
    )
    return data
  },

  /**
   * Rotate refresh token and obtain a fresh access token.
   */
  refresh: async (refreshToken: string): Promise<TokenResponse> => {
    const { data } = await apiClient.post<TokenResponse>('/api/v1/auth/refresh', {
      refresh_token: refreshToken,
    })
    return data
  },

  /**
   * Revoke refresh token and terminate session on the server.
   */
  logout: async (refreshToken: string): Promise<{ message: string }> => {
    const { data } = await apiClient.post<{ message: string }>('/api/v1/auth/logout', {
      refresh_token: refreshToken,
    })
    return data
  },

  /**
   * Fetch current authenticated user's profile.
   */
  getMe: async (): Promise<User> => {
    const { data } = await apiClient.get<User>('/api/v1/auth/me')
    return data
  },
}
