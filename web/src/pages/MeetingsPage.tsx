/**
 * MeetingsPage: Manage, create, and launch meeting sessions.
 * Allows users to create mock or external meetings, connect bots, and view session history.
 */

import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Calendar,
  Clock,
  ExternalLink,
  Mic,
  Plus,
  Radio,
  RefreshCw,
  Sparkles,
  Users,
  XCircle,
} from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { Spinner } from '@/components/ui/Spinner'
import apiClient from '@/services/apiClient'
import { meetingsService } from '@/services/meetings'
import type { CreateMeetingPayload, Meeting } from '@/types'

export default function MeetingsPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [showCreateModal, setShowCreateModal] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionSuccess, setActionSuccess] = useState<string | null>(null)

  // New meeting form state
  const [title, setTitle] = useState('')
  const [platform, setPlatform] = useState('mock')
  const [externalId, setExternalId] = useState('')
  const [meetingUrl, setMeetingUrl] = useState('')

  const [term, setTerm] = useState('')
  const history = useQuery({
    queryKey: ['history-search', term],
    enabled: term.trim().length >= 2,
    queryFn: async ({ signal }) => (await apiClient.get<Array<{ id: string; meeting_id: string; title: string; text: string; start: number }>>(
      '/api/v1/meetings/history/search', { params: { term: term.trim() }, signal })).data,
  })

  // Fetch meetings
  const {
    data: meetings = [],
    isLoading,
    isError,
    refetch,
  } = useQuery<Meeting[]>({
    queryKey: ['meetings'],
    queryFn: meetingsService.listMeetings,
    refetchInterval: 5000, // Poll every 5s for live updates
  })

  // Create meeting mutation
  const createMutation = useMutation({
    mutationFn: (payload: CreateMeetingPayload) => meetingsService.createMeeting(payload),
    onSuccess: (newMeeting) => {
      setActionSuccess(`Meeting "${newMeeting.title}" created successfully!`)
      setActionError(null)
      setShowCreateModal(false)
      setTitle('')
      setExternalId('')
      setMeetingUrl('')
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to create meeting'
      setActionError(msg)
    },
  })

  const quickVoiceNoteMutation = useMutation({
    mutationFn: async () => {
      const meeting = await meetingsService.createMeeting({
        title: `Voice note · ${new Date().toLocaleString()}`,
        platform: 'mock',
      })
      await meetingsService.connectMeeting(meeting.id)
      return meeting
    },
    onSuccess: (meeting) => {
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
      navigate(`/meetings/${meeting.id}?start_capture=1`)
    },
    onError: (err: unknown) => {
      setActionError(err instanceof Error ? err.message : 'Could not start a voice note.')
    },
  })

  // Connect meeting mutation
  const connectMutation = useMutation({
    mutationFn: (meetingId: string) => meetingsService.connectMeeting(meetingId),
    onSuccess: (_, meetingId) => {
      setActionSuccess('Connected to meeting! Streaming session is now active.')
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
      queryClient.invalidateQueries({ queryKey: ['meeting', meetingId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to connect to meeting'
      setActionError(msg)
    },
  })

  // Disconnect meeting mutation
  const disconnectMutation = useMutation({
    mutationFn: (meetingId: string) => meetingsService.disconnectMeeting(meetingId),
    onSuccess: () => {
      setActionSuccess('Disconnected from meeting. Session concluded.')
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to disconnect meeting'
      setActionError(msg)
    },
  })

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) {
      setActionError('Meeting title is required.')
      return
    }
    createMutation.mutate({
      title: title.trim(),
      platform,
      external_meeting_id: externalId.trim() || undefined,
      meeting_url: meetingUrl.trim() || undefined,
    })
  }

  const handleQuickCreateMock = () => {
    createMutation.mutate({
      title: 'Sync with AI Engineering Team',
      platform: 'mock',
    })
  }

  const getPlatformBadge = (plat: string) => {
    switch (plat.toLowerCase()) {
      case 'mock':
        return <Badge variant="warning">Mock Dev</Badge>
      case 'zoom':
        return <Badge variant="info">Zoom</Badge>
      case 'google_meet':
        return <Badge variant="success">Google Meet</Badge>
      case 'microsoft_teams':
        return <Badge variant="neutral">Teams</Badge>
      case 'youtube_live':
        return <Badge variant="info">YouTube Live</Badge>
      default:
        return <Badge variant="neutral">{plat}</Badge>
    }
  }

  const getStatusBadge = (status: string) => {
    switch (status.toLowerCase()) {
      case 'connected':
        return (
          <Badge variant="success" dot>
            Live Connected
          </Badge>
        )
      case 'scheduled':
        return <Badge variant="neutral">Scheduled</Badge>
      case 'completed':
        return <Badge variant="neutral">Completed</Badge>
      default:
        return <Badge variant="neutral">{status}</Badge>
    }
  }

  return (
    <main className="mx-auto max-w-6xl px-6 py-10 space-y-8 animate-slide-up">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-surface-900">
            Meetings
          </h1>
          <p className="text-sm text-surface-500">
            Manage your scheduled meetings, launch streaming capture bots, and view session activity.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            isLoading={quickVoiceNoteMutation.isPending}
            onClick={() => quickVoiceNoteMutation.mutate()}
            leftIcon={<Mic className="h-3.5 w-3.5" />}
          >
            Quick voice note
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => refetch()}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
          >
            Refresh
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => setShowCreateModal(true)}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            New Meeting
          </Button>
        </div>
      </div>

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

      {/* Mock Dev Quick-Start Callout */}
      <div className="rounded-xl border border-amber-200/80 bg-amber-50/50 p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="rounded-lg bg-amber-100 p-2 text-amber-700">
            <Sparkles className="h-4 w-4" />
          </div>
          <div>
            <h3 className="text-xs font-semibold text-amber-900 uppercase tracking-wider">
              Local Development Mode Active
            </h3>
            <p className="text-xs text-amber-800 leading-relaxed mt-0.5">
              Test full meeting lifecycle, live attendee join/leave simulations, and session tracking without external credentials.
            </p>
          </div>
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="shrink-0 bg-white hover:bg-amber-100 text-amber-900 border-amber-300"
          onClick={handleQuickCreateMock}
          isLoading={createMutation.isPending}
        >
          Quick Create Mock Session
        </Button>
      </div>

      {/* Create Meeting Modal Dialog */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4">
          <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl border border-surface-200 animate-slide-up">
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-surface-100">
              <h2 className="text-lg font-bold text-surface-900">Create New Meeting</h2>
              <button
                onClick={() => setShowCreateModal(false)}
                className="text-surface-400 hover:text-surface-600 text-lg leading-none p-1"
                aria-label="Close modal"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleCreateSubmit} className="space-y-4">
              <Input
                label="Meeting Title"
                placeholder="e.g. Weekly Product Strategy Sync"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                required
                autoFocus
              />

              <div>
                <label className="block text-xs font-medium text-surface-700 mb-1.5">
                  Conferencing Platform
                </label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: 'mock', name: 'Mock Provider (Dev)', badge: 'Recommended' },
                    { id: 'zoom', name: 'Zoom', badge: 'RTMS' },
                    { id: 'google_meet', name: 'Google Meet', badge: 'Preview' },
                    { id: 'microsoft_teams', name: 'MS Teams', badge: 'Bot API' },
                    { id: 'youtube_live', name: 'YouTube Live', badge: 'Browser audio' },
                  ].map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setPlatform(p.id)}
                      className={`flex flex-col items-start p-3 rounded-lg border text-left transition-all ${
                        platform === p.id
                          ? 'border-brand-600 bg-brand-50/60 ring-2 ring-brand-600/20'
                          : 'border-surface-200 hover:border-surface-300 bg-white'
                      }`}
                    >
                      <span className="text-xs font-semibold text-surface-900">{p.name}</span>
                      <span className="text-[10px] text-surface-500">{p.badge}</span>
                    </button>
                  ))}
                </div>
              </div>

              {platform !== 'mock' && (
                <>
                  {platform !== 'youtube_live' && (
                    <Input
                      label="External Meeting ID (Optional)"
                      placeholder="e.g. 849-2041-9920 or space-id"
                      value={externalId}
                      onChange={(e) => setExternalId(e.target.value)}
                    />
                  )}
                  <Input
                    label={platform === 'youtube_live' ? 'YouTube video or Live URL' : 'Meeting Join URL (Optional)'}
                    placeholder={platform === 'youtube_live' ? 'https://www.youtube.com/watch?v=...' : 'https://zoom.us/j/... or https://meet.google.com/...'}
                    type="url"
                    value={meetingUrl}
                    onChange={(e) => setMeetingUrl(e.target.value)}
                    required={platform === 'youtube_live'}
                  />
                </>
              )}

              <div className="pt-3 border-t border-surface-100 flex items-center justify-end gap-3">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowCreateModal(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  isLoading={createMutation.isPending}
                >
                  Create Meeting
                </Button>
              </div>
            </form>
          </div>
        </div>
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
          Failed to load meetings. Please ensure your backend is running.
        </Alert>
      )}

      {/* Empty State */}
      {!isLoading && !isError && meetings.length === 0 && (
        <Card padding="lg" className="text-center py-12 border-dashed">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-brand-50 text-brand-600 mb-3">
            <Calendar className="h-6 w-6" />
          </div>
          <h2 className="text-base font-semibold text-surface-900">No meetings recorded</h2>
          <p className="text-xs text-surface-500 max-w-sm mx-auto mt-1 mb-6">
            Get started by creating a meeting session. You can connect MeetMind AI bots to capture live discussions.
          </p>
          <Button
            variant="primary"
            size="sm"
            onClick={() => setShowCreateModal(true)}
            leftIcon={<Plus className="h-4 w-4" />}
          >
            Create Your First Meeting
          </Button>
        </Card>
      )}

      {/* Meeting Cards List */}
      {!isLoading && !isError && meetings.length > 0 && (
        <div className="space-y-3">
          {meetings.map((meeting) => {
            const isConnecting =
              connectMutation.isPending && connectMutation.variables === meeting.id
            const isDisconnecting =
              disconnectMutation.isPending && disconnectMutation.variables === meeting.id
            const isLive = meeting.status === 'connected'

            return (
              <Card
                key={meeting.id}
                padding="md"
                className={`transition-all hover:border-surface-300 ${
                  isLive ? 'border-brand-500/50 bg-brand-50/20 shadow-sm' : ''
                }`}
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                  {/* Left: Meeting Info */}
                  <div className="space-y-1.5 flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <h2 className="text-base font-semibold text-surface-900 truncate">
                        {meeting.title}
                      </h2>
                      {getPlatformBadge(meeting.platform)}
                      {getStatusBadge(meeting.status)}
                    </div>

                    <div className="flex items-center gap-4 text-xs text-surface-500 flex-wrap">
                      <span className="flex items-center gap-1">
                        <Users className="h-3.5 w-3.5 text-surface-400" />
                        {meeting.participants_count} {meeting.participants_count === 1 ? 'attendee' : 'attendees'}
                      </span>

                      {meeting.external_meeting_id && (
                        <span className="font-mono text-[11px] text-surface-600 bg-surface-100 px-1.5 py-0.5 rounded">
                          ID: {meeting.external_meeting_id}
                        </span>
                      )}

                      <span className="flex items-center gap-1">
                        <Clock className="h-3.5 w-3.5 text-surface-400" />
                        {new Date(meeting.created_at).toLocaleDateString([], {
                          month: 'short',
                          day: 'numeric',
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </span>

                      {meeting.meeting_url && (
                        <a
                          href={meeting.meeting_url}
                          target="_blank"
                          rel="noreferrer"
                          className="flex items-center gap-1 text-brand-600 hover:text-brand-700 hover:underline"
                        >
                          Join URL
                          <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </div>

                  {/* Right: Actions */}
                  <div className="flex items-center gap-2 shrink-0">
                    {isLive ? (
                      <Button
                        variant="danger"
                        size="sm"
                        isLoading={isDisconnecting}
                        onClick={() => disconnectMutation.mutate(meeting.id)}
                        leftIcon={<XCircle className="h-3.5 w-3.5" />}
                      >
                        Disconnect
                      </Button>
                    ) : (
                      <Button
                        variant="secondary"
                        size="sm"
                        isLoading={isConnecting}
                        onClick={() => connectMutation.mutate(meeting.id)}
                        leftIcon={<Radio className="h-3.5 w-3.5 text-brand-600" />}
                      >
                        Connect Bot
                      </Button>
                    )}

                    <Link to={`/meetings/${meeting.id}`}>
                      <Button
                        variant="primary"
                        size="sm"
                        rightIcon={<ArrowRight className="h-3.5 w-3.5" />}
                      >
                        View Details
                      </Button>
                    </Link>
                  </div>
                </div>
              </Card>
            )
          })}
        </div>
      )}
      <section className="space-y-3">
        <h2 className="font-semibold">Search meeting history</h2>
        <input aria-label="Search past discussions" maxLength={200} className="border rounded p-2" placeholder="Search past discussions" value={term} onChange={e => setTerm(e.target.value)} />
        {term.trim().length >= 2 && (history.isError ? <p>Search failed.</p> : history.isPending ? <p>Searching…</p> :
          history.data.length ? history.data.map(row => <p key={row.id}><Link className="underline" to={`/meetings/${row.meeting_id}`}>{row.title} · {Math.floor(row.start)}s</Link> {row.text}</p>) : <p>No matching transcript segments.</p>)}
      </section>
    </main>
  )
}
