import { useEffect, useRef } from 'react'
import { Card } from '@/components/ui/Card'
import type { LiveTranscript, MeetingSocketState } from '@/hooks/useMeetingWebSocket'

interface LiveTranscriptPanelProps {
  transcripts: LiveTranscript[]
  state: MeetingSocketState
  error?: string | null
}

function formatOffset(seconds?: number): string {
  if (seconds === undefined || !Number.isFinite(seconds)) return '—'
  const wholeSeconds = Math.max(0, Math.floor(seconds))
  return `${Math.floor(wholeSeconds / 60).toString().padStart(2, '0')}:${(wholeSeconds % 60).toString().padStart(2, '0')}`
}

export function LiveTranscriptPanel({ transcripts, state, error }: LiveTranscriptPanelProps) {
  const bottomRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const bottom = bottomRef.current
    const panel = bottom?.parentElement
    if (panel && panel.scrollHeight - panel.scrollTop - panel.clientHeight < 80) {
      bottom?.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [transcripts])

  return (
    <Card padding="md" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-bold text-surface-900">Live transcript</h2>
          <p className="text-xs text-surface-500">Interim speech and confirmed transcript segments</p>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${
            state === 'connected' ? 'bg-emerald-50 text-emerald-700' :
              state === 'error' ? 'bg-red-50 text-red-700' : 'bg-amber-50 text-amber-700'
          }`}
          role="status"
          aria-label={`WebSocket ${state}`}
        >
          {state === 'connected' ? 'Live' : state === 'reconnecting' ? 'Reconnecting' : state}
        </span>
      </div>

      {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}

      <div className="max-h-80 space-y-2 overflow-y-auto rounded-lg border border-surface-100 bg-surface-50 p-3" aria-live="polite">
        {transcripts.length === 0 ? (
          <p className="py-8 text-center text-xs text-surface-500">
            {state === 'connected' ? 'Waiting for speech…' : 'Connect to the meeting to start live transcription.'}
          </p>
        ) : transcripts.map((item, index) => (
          <article
            key={`${item.stream_id ?? 'stream'}-${item.event_timestamp}-${index}`}
            className={`rounded-lg border px-3 py-2 ${item.is_final
              ? 'border-surface-200 bg-white text-surface-900'
              : 'border-brand-200 bg-brand-50/60 text-surface-600 italic'
            }`}
          >
            <div className="mb-1 flex flex-wrap items-center gap-x-2 text-[10px] font-medium text-surface-500">
              <time>{item.event_timestamp ? new Date(item.event_timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—'} · +{formatOffset(item.start_timestamp)}</time>
              <span>{item.speaker_id == null ? 'Speaker' : `Speaker ${item.speaker_id}`}</span>
              {!item.is_final && <span className="text-brand-700">Interim</span>}
              {item.is_final && <span className="text-emerald-700">Final</span>}
            </div>
            <p className="text-sm leading-relaxed">{item.transcript_text}</p>
          </article>
        ))}
        <div ref={bottomRef} data-testid="transcript-bottom" />
      </div>
    </Card>
  )
}
