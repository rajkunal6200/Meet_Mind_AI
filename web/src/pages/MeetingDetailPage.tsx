/**
 * MeetingDetailPage: Deep inspection, participant tracking, and real-time lifecycle simulation.
 */

import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowLeft,
  Clock,
  ExternalLink,
  Radio,
  RefreshCw,
  Sparkles,
  UserMinus,
  UserPlus,
  Users,
  XCircle,
  Trash2,
} from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { Spinner } from '@/components/ui/Spinner'
import { meetingsService } from '@/services/meetings'
import { useMeetingWebSocket } from '@/hooks/useMeetingWebSocket'
import { LiveTranscriptPanel } from '@/components/meeting/LiveTranscriptPanel'
import { useMeetingAudioCapture } from '@/hooks/useMeetingAudioCapture'
import type { MeetingAudioSource } from '@/hooks/useMeetingAudioCapture'
import { MeetingMemory } from "@/components/meeting/MeetingMemory"
import { MicrophoneCaptureControls } from '@/components/meeting/MicrophoneCaptureControls'
import type { MeetingDetail, SimulateParticipantPayload } from '@/types'

export default function MeetingDetailPage() {
  const { id: meetingId } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()

  const [actionError, setActionError] = useState<string | null>(null)
  const [actionSuccess, setActionSuccess] = useState<string | null>(null)

  // Simulation form state
  const [simName, setSimName] = useState('')
  const [simEmail, setSimEmail] = useState('')
  const [simRole, setSimRole] = useState('attendee')
  const [captureSource, setCaptureSource] = useState<MeetingAudioSource>('microphone')
  const [spokenLanguage, setSpokenLanguage] = useState('auto')

  // Fetch meeting detail
  const {
    data: meeting,
    isLoading,
    isError,
    refetch,
  } = useQuery<MeetingDetail>({
    queryKey: ['meeting', meetingId],
    queryFn: () => meetingsService.getMeeting(meetingId!),
    enabled: Boolean(meetingId),
    refetchInterval: (query) => (query.state.data?.status === 'connected' ? 3000 : 10000),
  })

  const liveSocket = useMeetingWebSocket(meetingId, meeting?.status === 'connected')
  const microphone = useMeetingAudioCapture(meetingId)
  const startCapture = microphone.startCapture
  const selectedDeviceId = microphone.selectedDeviceId
  const autoCaptureStarted = useRef(false)
  const shouldStartCapture = searchParams.get('start_capture') === '1'

  useEffect(() => {
    if (!shouldStartCapture || meeting?.status !== 'connected' || autoCaptureStarted.current) return
    autoCaptureStarted.current = true
    void (async () => {
      await startCapture(selectedDeviceId, 'microphone', spokenLanguage)
      const nextParams = new URLSearchParams(searchParams)
      nextParams.delete('start_capture')
      setSearchParams(nextParams, { replace: true })
    })()
  }, [meeting?.status, searchParams, selectedDeviceId, setSearchParams, shouldStartCapture, spokenLanguage, startCapture])

  useEffect(() => {
    if (meeting?.platform === 'youtube_live') setCaptureSource('browser_tab')
  }, [meeting?.platform])

  useEffect(() => {
    if (meeting && meeting.status !== 'connected' && microphone.isRecording) {
      void microphone.stopCapture()
    }
  }, [meeting, microphone.isRecording, microphone.stopCapture])

  // Connect mutation
  const connectMutation = useMutation({
    mutationFn: () => meetingsService.connectMeeting(meetingId!),
    onSuccess: () => {
      setActionSuccess('Meeting session started. Audio capture stays off until you start it.')
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['meeting', meetingId] })
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to connect'
      setActionError(msg)
    },
  })

  const demo = useMutation({
    mutationFn: () => meetingsService.startAudioStream(meetingId!, 'mock'),
    onSuccess: () => setActionSuccess('Simulated discussion started. End Connection to finish.'),
    onError: () => setActionError('Could not start simulated discussion.'),
  })

  const deleteMutation = useMutation({
    mutationFn: async () => {
      await microphone.stopCapture()
      await meetingsService.deleteMeeting(meetingId!)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
      navigate('/meetings')
    },
    onError: (err: unknown) => {
      setActionError(err instanceof Error ? err.message : 'Could not delete this meeting.')
    },
  })

  // Disconnect mutation
  const disconnectMutation = useMutation({
    mutationFn: async () => {
      await microphone.stopCapture()
      await meetingsService.stopAudioStream(meetingId!)
      return meetingsService.disconnectMeeting(meetingId!)
    },
    onSuccess: () => {
      setActionSuccess('Meeting disconnected and session finalized.')
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['meeting', meetingId] })
      queryClient.invalidateQueries({ queryKey: ['meetings'] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to disconnect'
      setActionError(msg)
    },
  })

  // Simulate join mutation
  const joinMutation = useMutation({
    mutationFn: (payload: SimulateParticipantPayload) =>
      meetingsService.simulateJoin(meetingId!, payload),
    onSuccess: (p) => {
      setActionSuccess(`Simulated join: ${p.display_name} joined the meeting!`)
      setActionError(null)
      setSimName('')
      setSimEmail('')
      queryClient.invalidateQueries({ queryKey: ['meeting', meetingId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to simulate participant join'
      setActionError(msg)
    },
  })

  // Simulate leave mutation
  const leaveMutation = useMutation({
    mutationFn: (displayName: string) =>
      meetingsService.simulateLeave(meetingId!, displayName),
    onSuccess: (_, name) => {
      setActionSuccess(`Simulated departure: ${name} left the meeting.`)
      setActionError(null)
      queryClient.invalidateQueries({ queryKey: ['meeting', meetingId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : 'Failed to simulate leave'
      setActionError(msg)
    },
  })

  const handleSimulateJoin = (e: React.FormEvent) => {
    e.preventDefault()
    if (!simName.trim()) {
      setActionError('Participant name is required')
      return
    }
    joinMutation.mutate({
      display_name: simName.trim(),
      email: simEmail.trim() || undefined,
      role: simRole,
    })
  }

  if (isLoading) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-12 flex justify-center">
        <Spinner size="lg" />
      </main>
    )
  }

  if (isError || !meeting) {
    return (
      <main className="mx-auto max-w-5xl px-6 py-12 space-y-4">
        <Link
          to="/meetings"
          className="inline-flex items-center gap-1.5 text-xs text-surface-500 hover:text-surface-700"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Meetings
        </Link>
        <Alert variant="error">
          Meeting not found or you do not have permission to view it.
        </Alert>
      </main>
    )
  }

  const isLive = meeting.status === 'connected'
  const isMock = meeting.platform.toLowerCase() === 'mock'
  const isYoutubeLive = meeting.platform.toLowerCase() === 'youtube_live'
  const activeParticipants = meeting.participants.filter((p) => !p.left_at)

  return (
    <main className="mx-auto max-w-5xl px-6 py-10 space-y-8 animate-slide-up">
      {/* Top Navigation */}
      <div className="flex items-center justify-between">
        <Link
          to="/meetings"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-surface-500 hover:text-surface-700 transition-colors"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Meetings
        </Link>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => refetch()}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" />}
          >
            Refresh
          </Button>
          <Button
            variant="danger"
            size="sm"
            isLoading={deleteMutation.isPending}
            leftIcon={<Trash2 className="h-3.5 w-3.5" />}
            onClick={() => {
              if (window.confirm('Delete this meeting and permanently erase its transcript and reports?')) {
                deleteMutation.mutate()
              }
            }}
          >
            Delete history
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

      {/* Meeting Header Card */}
      <Card padding="md" className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div className="space-y-2">
            <div className="flex items-center gap-2 flex-wrap">
              <h1 className="text-xl font-bold text-surface-900 tracking-tight">
                {meeting.title}
              </h1>
              <Badge variant={isMock ? 'warning' : 'info'}>
                {meeting.platform.toUpperCase()}
              </Badge>
              {isLive ? (
                <Badge variant="success" dot>
                  Live Connected
                </Badge>
              ) : (
                <Badge variant="neutral">{meeting.status}</Badge>
              )}
              {isLive && (
                <Badge
                  variant={liveSocket.state === 'connected' ? 'success' : liveSocket.state === 'error' ? 'error' : 'warning'}
                  dot
                >
                  {liveSocket.state === 'connected' ? 'Transcript Live' : liveSocket.state === 'reconnecting' ? 'Reconnecting' : 'Socket ' + liveSocket.state}
                </Badge>
              )}
            </div>

            <div className="flex items-center gap-4 text-xs text-surface-500 flex-wrap">
              {meeting.external_meeting_id && (
                <span className="font-mono text-surface-700 bg-surface-100 px-2 py-0.5 rounded">
                  External ID: {meeting.external_meeting_id}
                </span>
              )}
              <span className="flex items-center gap-1">
                <Clock className="h-3.5 w-3.5 text-surface-400" />
                Created {new Date(meeting.created_at).toLocaleString()}
              </span>
              {meeting.meeting_url && (
                <a
                  href={meeting.meeting_url}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center gap-1 text-brand-600 hover:text-brand-700 font-medium"
                >
                  Open Meeting Link
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>
          </div>

          {/* Action buttons */}
          <div className="flex items-center gap-2 shrink-0">
            {isMock && isLive && <Button size="sm" onClick={() => demo.mutate()} isLoading={demo.isPending}>Start simulated discussion</Button>}
            {isLive ? (
              <Button
                variant="danger"
                size="sm"
                isLoading={disconnectMutation.isPending}
                onClick={() => disconnectMutation.mutate()}
                leftIcon={<XCircle className="h-3.5 w-3.5" />}
              >
                End Connection
              </Button>
            ) : (
              <Button
                variant="primary"
                size="sm"
                isLoading={connectMutation.isPending}
                onClick={() => connectMutation.mutate()}
                leftIcon={<Radio className="h-3.5 w-3.5" />}
              >
                Start capture session
              </Button>
            )}
          </div>
        </div>

        {!isMock && <p className="text-xs text-surface-500">
          {isYoutubeLive
            ? 'Start the capture session above, then start audio capture below and choose this MeetMind tab in the browser picker. Browser permission is required.'
            : 'Join the call in your browser, then choose “Shared browser tab or screen audio” below to capture its audio. Direct bot media access needs platform-specific setup.'}
        </p>}

        {/* Live Metrics Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-surface-100">
          <div className="rounded-lg bg-surface-50 p-3 border border-surface-100">
            <p className="text-[11px] font-medium text-surface-500 uppercase tracking-wider">
              Status
            </p>
            <p className="text-sm font-semibold text-surface-900 capitalize mt-0.5">
              {meeting.status}
            </p>
          </div>

          <div className="rounded-lg bg-surface-50 p-3 border border-surface-100">
            <p className="text-[11px] font-medium text-surface-500 uppercase tracking-wider">
              Active Attendees
            </p>
            <p className="text-sm font-semibold text-surface-900 mt-0.5">
              {activeParticipants.length}
            </p>
          </div>

          <div className="rounded-lg bg-surface-50 p-3 border border-surface-100">
            <p className="text-[11px] font-medium text-surface-500 uppercase tracking-wider">
              Capture Sessions
            </p>
            <p className="text-sm font-semibold text-surface-900 mt-0.5">
              {meeting.sessions.length}
            </p>
          </div>

          <div className="rounded-lg bg-surface-50 p-3 border border-surface-100">
            <p className="text-[11px] font-medium text-surface-500 uppercase tracking-wider">
              Started At
            </p>
            <p className="text-sm font-semibold text-surface-900 mt-0.5">
              {meeting.started_at
                ? new Date(meeting.started_at).toLocaleTimeString([], {
                    hour: '2-digit',
                    minute: '2-digit',
                  })
                : 'Not started'}
            </p>
          </div>
        </div>
      </Card>

      {isYoutubeLive && meeting.external_meeting_id && (
        <Card padding="md" className="space-y-3">
          <div>
            <h2 className="text-sm font-bold text-surface-900">YouTube stream</h2>
            <p className="mt-1 text-xs text-surface-500">Play the stream here, then use the audio capture panel below.</p>
          </div>
          <div className="aspect-video overflow-hidden rounded-xl bg-black">
            <iframe
              className="h-full w-full"
              src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(meeting.external_meeting_id)}?playsinline=1`}
              title={meeting.title}
              allow="autoplay; encrypted-media; picture-in-picture; web-share"
              referrerPolicy="strict-origin-when-cross-origin"
              allowFullScreen
            />
          </div>
          <p className="text-xs text-surface-500">If the stream owner disables embedding, open the original YouTube link and share that tab’s audio instead.</p>
        </Card>
      )}

      {isLive && (
        <MicrophoneCaptureControls
          captureState={microphone.captureState}
          permissionState={microphone.permissionState}
          connectionState={microphone.connectionState}
          devices={microphone.devices}
          selectedDeviceId={microphone.selectedDeviceId}
          captureSource={captureSource}
          language={spokenLanguage}
          droppedChunks={microphone.droppedChunks}
          error={microphone.error}
          transcriptionEngine={microphone.engineName ?? liveSocket.providerStatus?.provider}
          transcriptionModel={microphone.engineModel ?? liveSocket.providerStatus?.model}
          transcriptionState={
            liveSocket.providerStatus?.state === 'error'
              ? 'error'
              : microphone.engineState !== 'inactive'
              ? microphone.engineState
              : liveSocket.providerStatus?.state ?? 'inactive'
          }
          transcriptionError={liveSocket.providerStatus?.error}
          onDeviceChange={microphone.setSelectedDeviceId}
          onSourceChange={setCaptureSource}
          onLanguageChange={setSpokenLanguage}
          onStart={() => void microphone.startCapture(microphone.selectedDeviceId, captureSource, spokenLanguage)}
          onStop={() => void microphone.stopCapture()}
        />
      )}

      {isLive && (
        <LiveTranscriptPanel
          transcripts={liveSocket.transcripts}
          state={liveSocket.state}
          error={liveSocket.error}
        />
      )}

      {/* Mock Simulation Controls (Only visible for Mock platform) */}
      {isMock && (
        <Card padding="md" className="border-amber-200 bg-amber-50/30 space-y-4">
          <div className="flex items-center gap-2">
            <div className="rounded-md bg-amber-100 p-1.5 text-amber-700">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-amber-950">
                Mock Event Simulation Panel
              </h2>
              <p className="text-xs text-amber-800">
                Simulate realistic attendee join and departure events to verify real-time diarization and UI state.
              </p>
            </div>
          </div>

          <form
            onSubmit={handleSimulateJoin}
            className="grid grid-cols-1 sm:grid-cols-4 gap-3 pt-2"
          >
            <Input
              placeholder="Attendee Name (e.g. Jordan Lee)"
              value={simName}
              onChange={(e) => setSimName(e.target.value)}
              required
            />
            <Input
              type="email"
              placeholder="Email (optional)"
              value={simEmail}
              onChange={(e) => setSimEmail(e.target.value)}
            />
            <select
              value={simRole}
              onChange={(e) => setSimRole(e.target.value)}
              className="rounded-lg border border-surface-300 bg-white px-3 py-2 text-xs text-surface-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500"
            >
              <option value="attendee">Attendee</option>
              <option value="cohost">Co-Host</option>
              <option value="host">Host</option>
            </select>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              isLoading={joinMutation.isPending}
              leftIcon={<UserPlus className="h-3.5 w-3.5" />}
            >
              Simulate Join
            </Button>
          </form>
        </Card>
      )}

      {/* Participants Section */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-surface-900 flex items-center gap-2">
            <Users className="h-4 w-4 text-surface-500" />
            Meeting Attendees ({meeting.participants.length})
          </h2>
          <span className="text-xs text-surface-500">
            {activeParticipants.length} currently active
          </span>
        </div>

        {meeting.participants.length === 0 ? (
          <Card padding="md" className="text-center py-8 text-surface-500 text-xs">
            No attendees have joined this meeting yet.
            {isMock && ' Use the simulation panel above or connect to seed participants.'}
          </Card>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {meeting.participants.map((p) => {
              const isPresent = !p.left_at
              return (
                <Card
                  key={p.id}
                  padding="sm"
                  className={`flex items-center justify-between transition-all ${
                    isPresent
                      ? 'border-surface-200 bg-white'
                      : 'border-surface-100 bg-surface-50/60 opacity-60'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div
                      className={`flex h-9 w-9 items-center justify-center rounded-full font-semibold text-xs shrink-0 ${
                        p.role === 'host'
                          ? 'bg-brand-100 text-brand-700'
                          : 'bg-surface-200 text-surface-700'
                      }`}
                    >
                      {p.display_name.charAt(0).toUpperCase()}
                    </div>

                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <p className="text-xs font-semibold text-surface-900 truncate">
                          {p.display_name}
                        </p>
                        <Badge
                          variant={p.role === 'host' ? 'info' : 'neutral'}
                          className="text-[10px] uppercase"
                        >
                          {p.role}
                        </Badge>
                      </div>
                      <p className="text-[11px] text-surface-400 truncate">
                        {p.email || 'No email registered'}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {isPresent ? (
                      <>
                        <Badge variant="success" dot className="text-[10px]">
                          Active
                        </Badge>
                        {isMock && (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-surface-400 hover:text-danger-600 p-1.5"
                            title="Simulate departure"
                            onClick={() => leaveMutation.mutate(p.display_name)}
                            isLoading={
                              leaveMutation.isPending &&
                              leaveMutation.variables === p.display_name
                            }
                          >
                            <UserMinus className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </>
                    ) : (
                      <Badge variant="neutral" className="text-[10px]">
                        Left{' '}
                        {new Date(p.left_at!).toLocaleTimeString([], {
                          hour: '2-digit',
                          minute: '2-digit',
                        })}
                      </Badge>
                    )}
                  </div>
                </Card>
              )
            })}
          </div>
        )}
      </div>

      <MeetingMemory id={meeting.id} live={isLive} />
      {/* Streaming Sessions Section */}
      <div className="space-y-3">
        <h2 className="text-base font-bold text-surface-900 flex items-center gap-2">
          <Radio className="h-4 w-4 text-surface-500" />
          Capture Session Logs ({meeting.sessions.length})
        </h2>

        {meeting.sessions.length === 0 ? (
          <Card padding="md" className="text-center py-6 text-surface-500 text-xs">
            No capture sessions have been initiated for this meeting.
          </Card>
        ) : (
          <div className="space-y-2">
            {meeting.sessions.map((s) => (
              <Card
                key={s.id}
                padding="sm"
                className="flex items-center justify-between text-xs border-surface-200"
              >
                <div className="flex items-center gap-3">
                  <div
                    className={`h-2.5 w-2.5 rounded-full ${
                      s.session_status === 'active' ? 'bg-emerald-500 animate-pulse' : 'bg-surface-300'
                    }`}
                  />
                  <div>
                    <p className="font-mono text-xs text-surface-800">
                      Session {s.provider_session_id || s.id.slice(0, 8)}
                    </p>
                    <p className="text-[11px] text-surface-400">
                      Started:{' '}
                      {s.started_at
                        ? new Date(s.started_at).toLocaleTimeString()
                        : 'Pending'}
                      {s.ended_at && ` · Ended: ${new Date(s.ended_at).toLocaleTimeString()}`}
                    </p>
                  </div>
                </div>

                <Badge
                  variant={s.session_status === 'active' ? 'success' : 'neutral'}
                  className="capitalize"
                >
                  {s.session_status}
                </Badge>
              </Card>
            ))}
          </div>
        )}
      </div>
    </main>
  )
}
