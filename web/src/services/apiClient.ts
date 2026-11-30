/**
 * Centralised Axios HTTP client for MeetMind AI.
 * Handles base URL, auth token injection, automatic token refresh queue, and error normalization.
 */

import axios, { AxiosError, type AxiosInstance, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { config } from '@/config'
import { useAuthStore } from '@/stores/authStore'
import type { ApiError, TokenResponse } from '@/types'

interface CustomRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

let isRefreshing = false
let failedQueue: Array<{
  resolve: (token: string) => void
  reject: (error: unknown) => void
}> = []

const processQueue = (error: unknown, token: string | null = null) => {
  failedQueue.forEach((prom) => {
    if (error) {
      prom.reject(error)
    } else if (token) {
      prom.resolve(token)
    }
  })
  failedQueue = []
}

const apiClient: AxiosInstance = axios.create({
  baseURL: config.apiBaseUrl,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
  timeout: 15_000,
  withCredentials: true,
})

// ── Request interceptor: attach Bearer token ──────────────────────────────────
apiClient.interceptors.request.use(
  (reqConfig: InternalAxiosRequestConfig) => {
    const token = useAuthStore.getState().accessToken
    if (token && !reqConfig.headers.Authorization) {
      reqConfig.headers.Authorization = `Bearer ${token}`
    }
    return reqConfig
  },
  (error: unknown) => Promise.reject(error),
)

// ── Response interceptor: handle 401 & rotate refresh token ───────────────────
apiClient.interceptors.response.use(
  (response: AxiosResponse) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as CustomRequestConfig | undefined

    // Check if error is 401 Unauthorized and not an auth endpoint that failed directly
    if (
      originalRequest &&
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !originalRequest.url?.includes('/auth/login') &&
      !originalRequest.url?.includes('/auth/register') &&
      !originalRequest.url?.includes('/auth/refresh')
    ) {
      if (isRefreshing) {
        // Queue this request while refresh is in progress
        return new Promise((resolve, reject) => {
          failedQueue.push({
            resolve: (token: string) => {
              originalRequest.headers.Authorization = `Bearer ${token}`
              resolve(apiClient(originalRequest))
            },
            reject: (err: unknown) => {
              reject(err)
            },
          })
        })
      }

      originalRequest._retry = true
      isRefreshing = true

      const currentRefreshToken = useAuthStore.getState().refreshToken

      if (!currentRefreshToken) {
        isRefreshing = false
        useAuthStore.getState().logout()
        return Promise.reject(normalizeError(error))
      }

      try {
        // Call refresh endpoint with standalone axios to bypass apiClient interceptors
        const { data } = await axios.post<TokenResponse>(
          `${config.apiBaseUrl}/api/v1/auth/refresh`,
          { refresh_token: currentRefreshToken },
          { headers: { 'Content-Type': 'application/json' } },
        )

        useAuthStore.getState().updateTokens(data.access_token, data.refresh_token)
        processQueue(null, data.access_token)

        originalRequest.headers.Authorization = `Bearer ${data.access_token}`
        return apiClient(originalRequest)
      } catch (refreshErr) {
        processQueue(refreshErr, null)
        useAuthStore.getState().logout()
        return Promise.reject(normalizeError(refreshErr as AxiosError))
      } finally {
        isRefreshing = false
      }
    }

    return Promise.reject(normalizeError(error))
  },
)

function normalizeError(error: AxiosError): ApiError {
  const apiError: ApiError = {
    message: 'An unexpected error occurred',
  }

  if (error.response) {
    const data = error.response.data as Record<string, unknown>
    apiError.message =
      (data?.detail as string) ||
      (data?.message as string) ||
      error.message ||
      'Server error'
    apiError.code = String(error.response.status)
  } else if (error.request) {
    apiError.message = 'Unable to reach the server. Please check your connection.'
  }

  return apiError
}

export default apiClient
