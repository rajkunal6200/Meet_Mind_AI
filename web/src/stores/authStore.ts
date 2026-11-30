/**
 * Zustand Authentication Store.
 * Manages user identity, JWT tokens, hydration, and session persistence.
 */

import { create } from 'zustand'
import type { AuthTokens, User } from '@/types'

const STORAGE_KEYS = {
  ACCESS_TOKEN: 'meetmind_access_token',
  REFRESH_TOKEN: 'meetmind_refresh_token',
  USER: 'meetmind_user',
} as const

interface AuthState {
  user: User | null
  accessToken: string | null
  refreshToken: string | null
  isAuthenticated: boolean
  isLoading: boolean

  // Actions
  setAuth: (tokens: AuthTokens, user: User) => void
  updateTokens: (accessToken: string, refreshToken: string) => void
  setUser: (user: User) => void
  logout: () => void
  initAuth: () => void
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  accessToken: null,
  refreshToken: null,
  isAuthenticated: false,
  isLoading: true,

  setAuth: (tokens, user) => {
    try {
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, tokens.access_token)
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, tokens.refresh_token)
      localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user))
    } catch {
      // Storage unavailable or disabled
    }

    set({
      user,
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
      isAuthenticated: true,
      isLoading: false,
    })
  },

  updateTokens: (accessToken, refreshToken) => {
    try {
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, accessToken)
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, refreshToken)
    } catch {
      // Storage unavailable
    }

    set({
      accessToken,
      refreshToken,
      isAuthenticated: true,
    })
  },

  setUser: (user) => {
    try {
      localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user))
    } catch {
      // Storage unavailable
    }
    set({ user })
  },

  logout: () => {
    try {
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN)
      localStorage.removeItem(STORAGE_KEYS.REFRESH_TOKEN)
      localStorage.removeItem(STORAGE_KEYS.USER)
    } catch {
      // Storage unavailable
    }

    set({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      isLoading: false,
    })
  },

  initAuth: () => {
    try {
      const accessToken = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN)
      const refreshToken = localStorage.getItem(STORAGE_KEYS.REFRESH_TOKEN)
      const userRaw = localStorage.getItem(STORAGE_KEYS.USER)

      if (accessToken && refreshToken && userRaw) {
        const user = JSON.parse(userRaw) as User
        set({
          user,
          accessToken,
          refreshToken,
          isAuthenticated: true,
          isLoading: false,
        })
        return
      }
    } catch {
      // Error reading local storage
    }

    set({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      isLoading: false,
    })
  },
}))
