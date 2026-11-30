/**
 * Tests for the Zustand useAuthStore.
 */

import { beforeEach, describe, expect, it } from 'vitest'
import { useAuthStore } from '@/stores/authStore'
import type { AuthTokens, User } from '@/types'

const mockUser: User = {
  id: '00000000-0000-0000-0000-000000000001',
  email: 'test@meetmind.ai',
  full_name: 'Test User',
  is_active: true,
  is_verified: false,
  created_at: '2026-10-30T22:00:00Z',
}

const mockTokens: AuthTokens = {
  access_token: 'mock-access-token',
  refresh_token: 'mock-refresh-token',
  token_type: 'bearer',
  expires_in: 900,
}

describe('useAuthStore', () => {
  beforeEach(() => {
    localStorage.clear()
    useAuthStore.getState().logout()
  })

  it('initializes with default unauthenticated state', () => {
    const state = useAuthStore.getState()
    expect(state.isAuthenticated).toBe(false)
    expect(state.user).toBeNull()
    expect(state.accessToken).toBeNull()
    expect(state.refreshToken).toBeNull()
  })

  it('setAuth updates state and persists to localStorage', () => {
    useAuthStore.getState().setAuth(mockTokens, mockUser)
    const state = useAuthStore.getState()

    expect(state.isAuthenticated).toBe(true)
    expect(state.user?.email).toBe('test@meetmind.ai')
    expect(state.accessToken).toBe('mock-access-token')
    expect(state.refreshToken).toBe('mock-refresh-token')

    expect(localStorage.getItem('meetmind_access_token')).toBe('mock-access-token')
    expect(localStorage.getItem('meetmind_refresh_token')).toBe('mock-refresh-token')
    expect(JSON.parse(localStorage.getItem('meetmind_user') || '{}').email).toBe('test@meetmind.ai')
  })

  it('updateTokens rotates tokens and updates localStorage', () => {
    useAuthStore.getState().setAuth(mockTokens, mockUser)
    useAuthStore.getState().updateTokens('new-access-token', 'new-refresh-token')

    const state = useAuthStore.getState()
    expect(state.accessToken).toBe('new-access-token')
    expect(state.refreshToken).toBe('new-refresh-token')
    expect(localStorage.getItem('meetmind_access_token')).toBe('new-access-token')
  })

  it('logout clears state and localStorage', () => {
    useAuthStore.getState().setAuth(mockTokens, mockUser)
    useAuthStore.getState().logout()

    const state = useAuthStore.getState()
    expect(state.isAuthenticated).toBe(false)
    expect(state.user).toBeNull()
    expect(state.accessToken).toBeNull()
    expect(localStorage.getItem('meetmind_access_token')).toBeNull()
  })

  it('initAuth hydrates state from localStorage', () => {
    localStorage.setItem('meetmind_access_token', 'stored-access')
    localStorage.setItem('meetmind_refresh_token', 'stored-refresh')
    localStorage.setItem('meetmind_user', JSON.stringify(mockUser))

    useAuthStore.getState().initAuth()
    const state = useAuthStore.getState()

    expect(state.isAuthenticated).toBe(true)
    expect(state.accessToken).toBe('stored-access')
    expect(state.user?.email).toBe('test@meetmind.ai')
  })
})
