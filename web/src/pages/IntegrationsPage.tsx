/**
 * IntegrationsPage: Manage third-party meeting platform connections.
 * Supports Zoom, Google Meet, Microsoft Teams, and the Mock Meeting Provider.
 */

import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  CheckCircle2,
  ExternalLink,
  Info,
  Plug,
  RefreshCw,
  ShieldCheck,
  Video,
  XCircle,
} from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { Spinner } from '@/components/ui/Spinner'
import { integrationsService } from '@/services/integrations'
import { meetingsService } from '@/services/meetings'
import type { ProviderCatalogItem } from '@/types'

function getErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error) return error.message
  if (typeof error === 'object' && error !== null && 'message' in error) {
    const message = (error as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) return message
  }
  return fallback
}

function getYoutubeVideoId(value: string): string | null {
  try {
    const url = new URL(value.trim())
    if (url.protocol !== 'https:') return null
    const host = url.hostname.toLowerCase().replace(/^www\./, '')
    if (host !== 'youtube.com' && host !== 'm.youtube.com' && host !== 'youtu.be') return null

    const parts = url.pathname.split('/').filter(Boolean)
    const videoId = host === 'youtu.be'
      ? parts[0]
      : url.searchParams.get('v') || (['live', 'embed', 'shorts'].includes(parts[0]) ? parts[1] : null)
    return videoId && /^[a-zA-Z0-9_-]{11}$/.test(videoId) ? videoId : null
  } catch {
    return null
  }
}

interface ProviderMetadata {
  description: string
  color: string
  bgColor: string
  permissions: string[]
  apiNotes: string
}

const PROVIDER_METADATA: Record<string, ProviderMetadata> = {
  mock: {
    description: 'Local simulation provider for zero-cost end-to-end lifecycle and attendee testing.',
    color: 'text-amber-700',
    bgColor: 'bg-amber-50 border-amber-200',
    permissions: ['Simulated audio frames', 'Simulated participant events', 'Lifecycle controls'],
    apiNotes: 'Production-ready sandbox for rapid development and automated validation.',
  },
  zoom: {
    description: 'Enterprise video conferencing with RTMS (Real-Time Media Streaming) integration.',
    color: 'text-blue-700',
    bgColor: 'bg-blue-50 border-blue-200',
    permissions: ['meeting:read:admin', 'meeting:write:admin', 'user:read:admin', 'RTMS media stream'],
    apiNotes: 'OAuth 2.0 app with webhook verification and WebSocket-based raw audio packet capture.',
  },
  google_meet: {
    description: 'Google Workspace real-time meetings with Google Meet REST and Media APIs.',
    color: 'text-emerald-700',
    bgColor: 'bg-emerald-50 border-emerald-200',
    permissions: ['https://www.googleapis.com/auth/meetings.space.readonly', 'Google Meet Media API (Preview)'],
    apiNotes: 'Direct media streaming requires Google Workspace Developer Preview or WebRTC bridge bot.',
  },
  microsoft_teams: {
    description: 'Microsoft 365 communications via Microsoft Graph API and Azure Bot Service.',
    color: 'text-indigo-700',
    bgColor: 'bg-indigo-50 border-indigo-200',
    permissions: ['OnlineMeetings.ReadWrite', 'Calls.AccessMedia.All (Admin Consent required)'],
    apiNotes: 'Direct audio access requires Azure Bot Services registered with Microsoft Identity Platform.',
  },
}

export default function IntegrationsPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionSuccess, setActionSuccess] = useState<string | null>(null)
  const [connectingProvider, setConnectingProvider] = useState<string | null>(null)
  const [youtubeUrl, setYoutubeUrl] = useState('')

  useEffect(() => {
    if (searchParams.get('status') !== 'connected') return
    const provider = searchParams.get('provider')?.replace('_', ' ')
    setActionSuccess(`Successfully connected ${provider || 'provider'}.`)
    queryClient.invalidateQueries({ queryKey: ['integrations'] })
    setSearchParams({}, { replace: true })
  }, [queryClient, searchParams, setSearchParams])

  // Fetch integration catalog and statuses
  const {
    data: catalog = [],
    isLoading,
    isError,
    refetch,
  } = useQuery<ProviderCatalogItem[]>({
    queryKey: ['integrations'],
    queryFn: integrationsService.listIntegrations,
  })

  // Disconnect mutation
  const disconnectMutation = useMutation({
    mutationFn: (provider: string) => integrationsService.disconnect(provider),
    onSuccess: (_, provider) => {
      setActionSuccess(`Successfully disconnected ${provider.replace('_', ' ')}.`)
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['integrations'] })
    },
    onError: (err: unknown) => {
      const msg = getErrorMessage(err, 'Failed to disconnect provider')
      setActionError(msg)
      setActionSuccess(null)
    },
  })

  const handleConnect = async (provider: ProviderCatalogItem) => {
    setActionError(null)
    setActionSuccess(null)
    setConnectingProvider(provider.platform)

    try {
      const response = await integrationsService.connect(provider.platform)

      if (provider.is_mock) {
        // Mock provider simulates direct immediate callback
        const url = new URL(response.authorization_url)
        const code = url.searchParams.get('code') || 'mock_code'
        const state = url.searchParams.get('state') || response.state
        await integrationsService.callback(provider.platform, code, state)

        setActionSuccess('Mock provider connected successfully! Ready for test sessions.')
        queryClient.invalidateQueries({ queryKey: ['integrations'] })
      } else {
        // Redirect browser to external OAuth provider consent screen
        window.location.href = response.authorization_url
      }
    } catch (err: unknown) {
      const msg = getErrorMessage(err, 'Failed to initiate connection')
      setActionError(msg)
    } finally {
      setConnectingProvider(null)
    }
  }

  const handleDisconnect = (platform: string) => {
    setActionError(null)
    setActionSuccess(null)
    disconnectMutation.mutate(platform)
  }

  const connectYoutubeStream = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setActionError(null)
    setActionSuccess(null)
    const videoId = getYoutubeVideoId(youtubeUrl)
    if (!videoId) {
      setActionError('Paste a valid YouTube video or Live URL.')
      return
    }

    setConnectingProvider('youtube_live')
    try {
      const meeting = await meetingsService.createMeeting({
        title: `YouTube Live · ${videoId}`,
        platform: 'youtube_live',
        external_meeting_id: videoId,
        meeting_url: youtubeUrl.trim(),
      })
      await meetingsService.connectMeeting(meeting.id)
      await queryClient.invalidateQueries({ queryKey: ['meetings'] })
      navigate(`/meetings/${meeting.id}`)
    } catch (error: unknown) {
      setActionError(getErrorMessage(error, 'Could not connect to this YouTube stream.'))
    } finally {
      setConnectingProvider(null)
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-10 space-y-8 animate-slide-up">
      {/* Header */}
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-surface-900">
            Platform Integrations
          </h1>
          <p className="text-sm text-surface-500">
            Connect third-party video conferencing providers to stream live meeting audio into MeetMind AI.
          </p>
        </div>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => refetch()}
          leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
        >
          Refresh Status
        </Button>
      </div>

      <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <p>
          Zoom, Google Meet, and Teams require your own developer app credentials and approved redirect URLs. The Mock provider only simulates meetings; it does not join real calls.
        </p>
      </div>

      <Card padding="md" className="space-y-4 border-red-200 bg-white">
        <div>
          <h2 className="text-sm font-semibold text-surface-900">Connect a YouTube Live stream</h2>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-surface-600">
            Paste a public YouTube video or live link. It opens inside MeetMind and starts a transcript session without an API key. Click Start capture on the next screen and allow this tab’s audio in the browser picker.
          </p>
        </div>
        <form onSubmit={(event) => void connectYoutubeStream(event)} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <Input
            className="min-w-0 flex-1"
            label="YouTube link"
            placeholder="https://www.youtube.com/watch?v=..."
            type="url"
            value={youtubeUrl}
            onChange={(event) => setYoutubeUrl(event.target.value)}
            required
          />
          <Button type="submit" isLoading={connectingProvider === 'youtube_live'}>
            Open & capture
          </Button>
        </form>
      </Card>

      {/* Notifications */}
      {actionSuccess && (
        <Alert variant="success" onDismiss={() => setActionSuccess(null)}>
          {actionSuccess}
        </Alert>
      )}

      {actionError && (
        <Alert variant="error" onDismiss={() => setActionError(null)}>
          {actionError}
        </Alert>
      )}

      {/* Loading state */}
      {isLoading && (
        <div className="flex h-64 items-center justify-center">
          <Spinner size="lg" />
        </div>
      )}

      {/* Error state */}
      {isError && (
        <Alert variant="error">
          Failed to load integration providers. Please check your backend connection.
        </Alert>
      )}

      {/* Provider Cards Grid */}
      {!isLoading && !isError && (
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          {catalog.map((provider) => {
            const meta = PROVIDER_METADATA[provider.platform] || {
              description: 'Meeting conferencing provider.',
              color: 'text-surface-700',
              bgColor: 'bg-surface-50 border-surface-200',
              permissions: ['Standard audio/read access'],
              apiNotes: 'Standard OAuth 2.0 integration.',
            }
            const isConnecting = connectingProvider === provider.platform
            const isDisconnecting =
              disconnectMutation.isPending && disconnectMutation.variables === provider.platform

            return (
              <Card
                key={provider.id}
                padding="md"
                className="flex flex-col justify-between border transition-shadow hover:shadow-md"
              >
                <div className="space-y-4">
                  {/* Top Bar with Icon and Badge */}
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div
                        className={`flex h-11 w-11 items-center justify-center rounded-xl border ${meta.bgColor}`}
                      >
                        {provider.is_mock ? (
                          <Plug className={`h-5 w-5 ${meta.color}`} />
                        ) : (
                          <Video className={`h-5 w-5 ${meta.color}`} />
                        )}
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h2 className="text-base font-semibold text-surface-900">
                            {provider.name}
                          </h2>
                          {provider.is_mock && (
                            <Badge variant="warning">Dev Mock</Badge>
                          )}
                        </div>
                        <p className="text-xs text-surface-500 capitalize">
                          {provider.platform.replace('_', ' ')} Platform
                        </p>
                      </div>
                    </div>

                    {provider.is_connected ? (
                      <Badge variant="success" dot>
                        Connected
                      </Badge>
                    ) : (
                      <Badge variant="neutral">Not Connected</Badge>
                    )}
                  </div>

                  {/* Description */}
                  <p className="text-xs leading-relaxed text-surface-600">
                    {meta.description}
                  </p>

                  {/* Connected Account Info if active */}
                  {provider.is_connected && provider.connected_account_email && (
                    <div className="rounded-md bg-emerald-50/60 p-2.5 text-xs text-emerald-800 border border-emerald-200/50 flex items-center gap-2">
                      <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                      <span className="font-mono truncate">
                        Linked: {provider.connected_account_email}
                      </span>
                    </div>
                  )}

                  {/* Required Permissions */}
                  <div className="space-y-1.5 pt-1">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-surface-400">
                      Required Permissions & Scopes
                    </p>
                    <ul className="space-y-1">
                      {meta.permissions.map((perm) => (
                        <li key={perm} className="flex items-center gap-2 text-xs text-surface-600">
                          <ShieldCheck className="h-3.5 w-3.5 text-surface-400 shrink-0" />
                          <code className="text-[11px] text-surface-700 bg-surface-100 px-1 py-0.5 rounded">
                            {perm}
                          </code>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {/* Architecture & API Notes */}
                  <div className="rounded-lg bg-surface-50 p-3 border border-surface-100 text-xs text-surface-600 flex items-start gap-2">
                    <Info className="h-4 w-4 text-surface-400 shrink-0 mt-0.5" />
                    <p className="text-[11px] leading-normal">{meta.apiNotes}</p>
                  </div>
                </div>

                {/* Footer Action Buttons */}
                <div className="pt-5 mt-4 border-t border-surface-100 flex items-center justify-end gap-3">
                  {provider.is_connected ? (
                    <Button
                      variant="danger"
                      size="sm"
                      isLoading={isDisconnecting}
                      onClick={() => handleDisconnect(provider.platform)}
                      leftIcon={<XCircle className="h-3.5 w-3.5" />}
                    >
                      Disconnect
                    </Button>
                  ) : (
                    <Button
                      variant={provider.is_mock ? 'primary' : 'secondary'}
                      size="sm"
                      isLoading={isConnecting}
                      onClick={() => handleConnect(provider)}
                      leftIcon={
                        provider.is_mock ? (
                          <Plug className="h-3.5 w-3.5" />
                        ) : (
                          <ExternalLink className="h-3.5 w-3.5" />
                        )
                      }
                    >
                      {provider.is_mock ? 'Enable Mock Provider' : 'Connect via OAuth'}
                    </Button>
                  )}
                </div>
              </Card>
            )
          })}
        </div>
      )}
    </main>
  )
}
