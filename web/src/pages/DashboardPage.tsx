/**
 * DashboardPage: Protected landing area for authenticated MeetMind AI users.
 */

import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Activity, ArrowRight, Calendar, CheckCircle2, Clock, Plug, Sparkles, UserCheck } from 'lucide-react'
import { Badge } from '@/components/ui/Badge'
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'
import { meetingsService } from '@/services/meetings'
import { useAuthStore } from '@/stores/authStore'

export default function DashboardPage() {
  const { user } = useAuthStore()
  const { data: meetings = [], isPending, isError } = useQuery({
    queryKey: ['meetings'],
    queryFn: meetingsService.listMeetings,
    refetchInterval: 5000,
  })
  const liveMeetings = meetings.filter((meeting) => meeting.status === 'connected')
  const recentMeetings = meetings.slice(0, 4)

  return (
    <main className="mx-auto max-w-6xl px-6 py-10 space-y-8 animate-slide-up">
      {/* Welcome banner */}
      <div className="space-y-1">
        <h1 className="text-2xl font-bold tracking-tight text-surface-900">
          Welcome back, {user?.full_name || 'Partner'}
        </h1>
        <p className="text-sm text-surface-500">
          MeetMind AI workspace · {user?.email}
        </p>
      </div>

      {/* Account Info Card */}
      <Card padding="md">
        <CardHeader>
          <div>
            <CardTitle>Account Overview</CardTitle>
            <CardDescription>Your authenticated MeetMind identity and session state</CardDescription>
          </div>
          <Badge variant="success" dot>
            Authenticated
          </Badge>
        </CardHeader>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3 pt-2">
          <div className="rounded-lg bg-surface-50 p-4 border border-surface-100">
            <div className="flex items-center gap-2 text-surface-500 mb-1">
              <UserCheck className="h-4 w-4 text-brand-600" />
              <span className="text-xs font-medium">User ID</span>
            </div>
            <p className="text-xs font-mono text-surface-700 truncate" title={user?.id}>
              {user?.id}
            </p>
          </div>

          <div className="rounded-lg bg-surface-50 p-4 border border-surface-100">
            <div className="flex items-center gap-2 text-surface-500 mb-1">
              <Clock className="h-4 w-4 text-brand-600" />
              <span className="text-xs font-medium">Member Since</span>
            </div>
            <p className="text-xs font-medium text-surface-800">
              {user?.created_at ? new Date(user.created_at).toLocaleDateString() : 'Today'}
            </p>
          </div>

          <div className="rounded-lg bg-surface-50 p-4 border border-surface-100">
            <div className="flex items-center gap-2 text-surface-500 mb-1">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              <span className="text-xs font-medium">Status</span>
            </div>
            <p className="text-xs font-medium text-emerald-700">
              Active Member
            </p>
          </div>
        </div>
      </Card>

      <section className="grid grid-cols-1 gap-4 sm:grid-cols-3" aria-label="Workspace summary">
        <Card padding="sm" className="flex items-center gap-3">
          <div className="rounded-lg bg-brand-50 p-2 text-brand-600"><Calendar className="h-4 w-4" /></div>
          <div><p className="text-xs text-surface-500">All meetings</p><p className="text-lg font-semibold">{isPending ? '…' : isError ? '—' : meetings.length}</p></div>
        </Card>
        <Card padding="sm" className="flex items-center gap-3">
          <div className="rounded-lg bg-emerald-50 p-2 text-emerald-600"><Activity className="h-4 w-4" /></div>
          <div><p className="text-xs text-surface-500">Live now</p><p className="text-lg font-semibold">{isPending ? '…' : isError ? '—' : liveMeetings.length}</p></div>
        </Card>
        <Link to="/meetings" className="group">
          <Card padding="sm" className="flex h-full items-center justify-between border-brand-200 bg-brand-50/50 transition-colors group-hover:bg-brand-50">
            <div><p className="text-sm font-semibold text-brand-900">Start a meeting</p><p className="text-xs text-brand-700">Create a session or connect a bot</p></div>
            <ArrowRight className="h-4 w-4 text-brand-700" />
          </Card>
        </Link>
      </section>

      <section className="space-y-3" aria-labelledby="recent-meetings-heading">
        <div className="flex items-center justify-between">
          <div>
            <h2 id="recent-meetings-heading" className="text-base font-semibold text-surface-900">Recent meetings</h2>
            <p className="text-xs text-surface-500">Pick up where you left off.</p>
          </div>
          <Link to="/meetings" className="text-xs font-medium text-brand-700 hover:text-brand-800">View all</Link>
        </div>
        {isError ? (
          <Card padding="md" className="text-sm text-surface-600">Meetings could not be loaded. <Link to="/meetings" className="font-medium text-brand-700">Open meetings</Link> to retry.</Card>
        ) : recentMeetings.length === 0 && !isPending ? (
          <Card padding="md" className="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div><p className="text-sm font-medium text-surface-800">No meetings yet</p><p className="text-xs text-surface-500">Create a meeting to start capturing and organizing discussions.</p></div>
            <Link to="/meetings" className="text-xs font-semibold text-brand-700">Create your first meeting <span aria-hidden="true">→</span></Link>
          </Card>
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {(isPending ? [] : recentMeetings).map((meeting) => (
              <Link to={`/meetings/${meeting.id}`} key={meeting.id} className="group">
                <Card padding="sm" className="flex items-center justify-between gap-4 transition-colors group-hover:border-brand-300">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-surface-900 group-hover:text-brand-700">{meeting.title}</p>
                    <p className="mt-1 text-xs text-surface-500">{meeting.platform.replace('_', ' ')} · {meeting.participants_count} attendee{meeting.participants_count === 1 ? '' : 's'}</p>
                  </div>
                  <Badge variant={meeting.status === 'connected' ? 'success' : 'neutral'} dot={meeting.status === 'connected'}>{meeting.status === 'connected' ? 'Live' : meeting.status}</Badge>
                </Card>
              </Link>
            ))}
            {isPending && <Card padding="sm" className="text-sm text-surface-500">Loading recent meetings…</Card>}
          </div>
        )}
      </section>

      {/* Feature modules */}
      <div className="space-y-3">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-surface-500">
          Workspace Modules
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4">
          <Link to="/meetings" className="block group">
            <Card padding="sm" className="space-y-2 h-full transition-all group-hover:border-brand-300 group-hover:shadow-sm">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-50 text-brand-600">
                <Calendar className="h-4 w-4" />
              </div>
              <p className="text-sm font-semibold text-surface-900 group-hover:text-brand-600">Meetings & Bots</p>
              <p className="text-xs text-surface-500">
                Launch streaming capture bots, simulate mock attendees, and view sessions.
              </p>
              <Badge variant="success">Active</Badge>
            </Card>
          </Link>

          <Link to="/integrations" className="block group">
            <Card padding="sm" className="space-y-2 h-full transition-all group-hover:border-brand-300 group-hover:shadow-sm">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                <Plug className="h-4 w-4" />
              </div>
              <p className="text-sm font-semibold text-surface-900 group-hover:text-brand-600">Integrations</p>
              <p className="text-xs text-surface-500">
                Manage Zoom RTMS, Google Meet, Microsoft Teams, and Mock provider.
              </p>
              <Badge variant="success">Active</Badge>
            </Card>
          </Link>

          <Link to="/meetings" className="block group">
            <Card padding="sm" className="space-y-2 h-full transition-all group-hover:border-brand-300 group-hover:shadow-sm">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600"><Sparkles className="h-4 w-4" /></div>
              <p className="text-sm font-semibold text-surface-900 group-hover:text-brand-600">Live Transcripts</p>
              <p className="text-xs text-surface-500">Capture microphone audio with local WhisperLive or optional Deepgram transcription.</p>
              <Badge variant="success">Available in meetings</Badge>
            </Card>
          </Link>

          <Link to="/meetings" className="block group">
            <Card padding="sm" className="space-y-2 h-full transition-all group-hover:border-brand-300 group-hover:shadow-sm">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-purple-50 text-purple-600"><CheckCircle2 className="h-4 w-4" /></div>
              <p className="text-sm font-semibold text-surface-900 group-hover:text-brand-600">Meeting Intelligence</p>
              <p className="text-xs text-surface-500">Review discussion, decisions, tasks, reports, and transcript grounded AI answers.</p>
              <Badge variant="success">Available in meetings</Badge>
            </Card>
          </Link>
        </div>
      </div>
    </main>
  )
}
