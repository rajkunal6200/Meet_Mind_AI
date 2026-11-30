/**
 * TanStack Query hooks for health check data.
 */

import { useQuery } from '@tanstack/react-query'
import { healthService } from '@/services/health'

export const HEALTH_QUERY_KEY = ['health'] as const

export function useHealthCheck() {
  return useQuery({
    queryKey: HEALTH_QUERY_KEY,
    queryFn: healthService.check,
    refetchInterval: 30_000, // poll every 30s
    retry: 2,
  })
}

export function usePing() {
  return useQuery({
    queryKey: ['ping'],
    queryFn: healthService.ping,
    retry: 1,
  })
}
