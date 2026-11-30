/**
 * StatusPage — displays live system health of the MeetMind AI backend.
 * This is Phase 1's primary UI — a clean system status dashboard.
 */

import { RefreshCw, Server, Database, Wifi } from 'lucide-react'
import { useHealthCheck } from '@/hooks/useHealth'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card, CardHeader, CardTitle, CardDescription } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import type { AppStatus, ServiceStatus } from '@/types'

function statusToBadgeVariant(status: AppStatus | ServiceStatus) {
  switch (status) {
    case 'healthy': return 'success' as const
    case 'degraded': return 'warning' as const
    case 'unhealthy': return 'error' as const
    default: return 'neutral' as const
  }
}

function ServiceIcon({ name }: { name: string }) {
  if (name === 'database') return <Database className="h-4 w-4 text-surface-500" />
  if (name === 'cache') return <Wifi className="h-4 w-4 text-surface-500" />
  return <Server className="h-4 w-4 text-surface-500" />
}

export default function StatusPage() {
  const { data, isLoading, isError, error, refetch, isFetching, dataUpdatedAt } = useHealthCheck()

  const lastUpdated = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString()
    : '—'

  return (
    <main className="mx-auto max-w-2xl px-6 py-12">
      {/* Page header */}
      <div className="mb-8">
        <div className="mb-1 flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight text-surface-900">System Status</h1>
          {data && (
            <Badge variant={statusToBadgeVariant(data.status)} dot>
              {data.status.charAt(0).toUpperCase() + data.status.slice(1)}
            </Badge>
          )}
        </div>
        <p className="text-sm text-surface-500">
          Real-time health of MeetMind AI services · last checked {lastUpdated}
        </p>
      </div>

      {/* Loading state */}
      {isLoading && (
        <div className="flex items-center justify-center py-24">
          <Spinner size="lg" />
        </div>
      )}

      {/* Error state */}
      {isError && !isLoading && (
        <Card className="border-red-200 bg-red-50">
          <div className="flex flex-col items-center gap-3 py-6 text-center">
            <p className="text-sm font-medium text-red-700">Cannot reach the backend API</p>
            <p className="text-xs text-red-500">
              {(error as { message?: string })?.message ?? 'Unknown error'}
            </p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => refetch()}
              isLoading={isFetching}
              leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
            >
              Retry
            </Button>
          </div>
        </Card>
      )}

      {/* Health data */}
      {data && !isLoading && (
        <div className="space-y-4 animate-slide-up">
          {/* Overview card */}
          <Card>
            <CardHeader>
              <div>
                <CardTitle>API Overview</CardTitle>
                <CardDescription className="mt-0.5">
                  Backend version {data.version} · {data.environment}
                </CardDescription>
              </div>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => refetch()}
                isLoading={isFetching}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
              >
                Refresh
              </Button>
            </CardHeader>
            <div className="rounded-lg bg-surface-50 px-4 py-3">
              <div className="flex items-center gap-2">
                <Badge variant={statusToBadgeVariant(data.status)} dot>
                  {data.status}
                </Badge>
                <span className="text-xs text-surface-500">Overall system status</span>
              </div>
            </div>
          </Card>

          {/* Service cards */}
          <div className="space-y-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-surface-500">
              Services
            </h2>
            {Object.entries(data.services).map(([name, service]) => (
              <Card key={name} padding="sm" className="flex items-center gap-4">
                <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-lg bg-surface-50">
                  <ServiceIcon name={name} />
                </div>
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium capitalize text-surface-900">{name}</p>
                  <p className="truncate text-xs text-surface-500">{service.message}</p>
                </div>
                <Badge variant={statusToBadgeVariant(service.status)} dot>
                  {service.status}
                </Badge>
              </Card>
            ))}
          </div>
        </div>
      )}
    </main>
  )
}
