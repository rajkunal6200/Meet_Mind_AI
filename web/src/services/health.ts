/**
 * Health check API service.
 */

import apiClient from './apiClient'
import type { HealthCheckResponse } from '@/types'

export const healthService = {
  /**
   * Full readiness check — queries PostgreSQL + Redis status.
   */
  check: async (): Promise<HealthCheckResponse> => {
    const { data } = await apiClient.get<HealthCheckResponse>('/api/v1/health')
    return data
  },

  /**
   * Lightweight liveness probe — just confirms the API is alive.
   */
  ping: async (): Promise<{ status: string; message: string }> => {
    const { data } = await apiClient.get<{ status: string; message: string }>('/api/v1/ping')
    return data
  },
}
