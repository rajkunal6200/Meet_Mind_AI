/**
 * Tests for apiClient interceptors: Bearer token injection and 401 token refresh.
 */

import axios from 'axios'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import apiClient from '@/services/apiClient'
import { useAuthStore } from '@/stores/authStore'

describe('apiClient', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.getState().logout()
  })

  it('attaches Bearer token from authStore to outgoing requests', async () => {
    useAuthStore.setState({ accessToken: 'test-jwt-bearer' })

    let capturedHeaders: Record<string, any> = {}

    apiClient.defaults.adapter = async (config) => {
      capturedHeaders = config.headers as Record<string, any>
      return {
        data: { status: 'ok' },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      }
    }

    await apiClient.get('/api/v1/ping')

    expect(capturedHeaders.Authorization).toBe('Bearer test-jwt-bearer')
  })

  it('attempts token refresh when receiving 401 on protected route', async () => {
    useAuthStore.setState({
      accessToken: 'expired-access',
      refreshToken: 'valid-refresh',
      isAuthenticated: true,
    })

    // Mock axios.post for the /auth/refresh call
    vi.spyOn(axios, 'post').mockResolvedValueOnce({
      data: {
        access_token: 'brand-new-access',
        refresh_token: 'brand-new-refresh',
        token_type: 'bearer',
        expires_in: 900,
      },
    })

    let attempts = 0
    let secondAttemptAuthHeader = ''

    apiClient.defaults.adapter = async (config) => {
      attempts++
      if (attempts === 1) {
        return Promise.reject({
          response: {
            status: 401,
            data: { detail: 'Token expired' },
          },
          config,
        })
      }
      secondAttemptAuthHeader = (config.headers as Record<string, any>).Authorization
      return {
        data: { id: 'u1' },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      }
    }

    const res = await apiClient.get('/api/v1/auth/me')

    expect(axios.post).toHaveBeenCalledWith(
      expect.stringContaining('/api/v1/auth/refresh'),
      { refresh_token: 'valid-refresh' },
      expect.any(Object),
    )
    expect(useAuthStore.getState().accessToken).toBe('brand-new-access')
    expect(useAuthStore.getState().refreshToken).toBe('brand-new-refresh')
    expect(secondAttemptAuthHeader).toBe('Bearer brand-new-access')
    expect(res.data).toEqual({ id: 'u1' })
  })
})
