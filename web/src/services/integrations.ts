/**
 * Integrations API Service.
 * Interacts with /api/v1/integrations endpoints.
 */

import apiClient from './apiClient'
import type {
  ConnectResponse,
  DisconnectResponse,
  ProviderCatalogItem,
} from '@/types'

export const integrationsService = {
  /**
   * List all supported meeting platforms and their connection status.
   */
  listIntegrations: async (): Promise<ProviderCatalogItem[]> => {
    const { data } = await apiClient.get<ProviderCatalogItem[]>('/api/v1/integrations')
    return data
  },

  /**
   * Initiate OAuth connection for a platform.
   */
  connect: async (provider: string, redirectUri?: string): Promise<ConnectResponse> => {
    const url = redirectUri
      ? `/api/v1/integrations/${provider}/connect?redirect_uri=${encodeURIComponent(redirectUri)}`
      : `/api/v1/integrations/${provider}/connect`
    const { data } = await apiClient.post<ConnectResponse>(url)
    return data
  },

  /**
   * Handle OAuth callback verification.
   */
  callback: async (provider: string, code: string, state: string): Promise<unknown> => {
    const { data } = await apiClient.get(
      `/api/v1/integrations/${provider}/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`
    )
    return data
  },

  /**
   * Disconnect and revoke credentials for a platform.
   */
  disconnect: async (provider: string): Promise<DisconnectResponse> => {
    const { data } = await apiClient.delete<DisconnectResponse>(
      `/api/v1/integrations/${provider}/disconnect`
    )
    return data
  },
}
