import { Mic, MicOff } from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import type { AudioInputDevice, MicrophoneCaptureState, MicrophonePermissionState } from '@/audio/audioTypes'
import type { AudioSocketState, MeetingAudioSource, TranscriptionEngineState } from '@/hooks/useMeetingAudioCapture'

interface MicrophoneCaptureControlsProps {
  captureState: MicrophoneCaptureState
  permissionState: MicrophonePermissionState
  connectionState: AudioSocketState
  devices: AudioInputDevice[]
  selectedDeviceId: string
  captureSource?: MeetingAudioSource
  language?: string
  droppedChunks: number
  error: string | null
  transcriptionEngine?: string | null
  transcriptionModel?: string | null
  transcriptionState?: TranscriptionEngineState | string
  transcriptionError?: string | null
  onDeviceChange: (deviceId: string) => void
  onSourceChange?: (source: MeetingAudioSource) => void
  onLanguageChange?: (language: string) => void
  onStart: () => void
  onStop: () => void
}

export function MicrophoneCaptureControls({
  captureState,
  permissionState,
  connectionState,
  devices,
  selectedDeviceId,
  captureSource = 'microphone',
  language = 'auto',
  droppedChunks,
  error,
  transcriptionEngine = null,
  transcriptionModel = null,
  transcriptionState = 'inactive',
  transcriptionError = null,
  onDeviceChange,
  onSourceChange = () => undefined,
  onLanguageChange = () => undefined,
  onStart,
  onStop,
}: MicrophoneCaptureControlsProps) {
  const isRecording = captureState === 'capturing'
  const isRequesting = captureState === 'requesting_permission'

  return (
    <Card padding="md" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-sm font-bold text-surface-900">Live audio capture</h2>
          <p className="mt-1 text-xs text-surface-500">
            Use a mic/loopback input or share audio from a browser tab or the whole screen. Raw audio is not saved.
          </p>
        </div>
        <div className="flex items-center gap-2" aria-live="polite">
          <span
            className={`h-2.5 w-2.5 rounded-full ${isRecording ? 'animate-pulse bg-red-500' : 'bg-surface-300'}`}
            aria-hidden="true"
          />
          <span className="text-xs font-semibold text-surface-700">
            {isRecording ? 'Audio capture is live' : 'Audio capture is off'}
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <label className="flex-1 space-y-1.5 text-xs font-medium text-surface-700">
          <span>Audio source</span>
          <select
            aria-label="Audio source"
            value={captureSource}
            disabled={isRecording || isRequesting}
            onChange={(event) => onSourceChange(event.target.value as MeetingAudioSource)}
            className="w-full rounded-lg border border-surface-300 bg-white px-3 py-2 text-xs text-surface-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500 disabled:bg-surface-50"
          >
            <option value="microphone">Microphone or system loopback device</option>
            <option value="browser_tab">Share browser tab, app, or screen audio</option>
          </select>
        </label>

        {captureSource === 'microphone' ? <label className="flex-1 space-y-1.5 text-xs font-medium text-surface-700">
          <span>Audio input device</span>
          <select
            aria-label="Microphone device"
            value={selectedDeviceId}
            disabled={isRecording || isRequesting}
            onChange={(event) => onDeviceChange(event.target.value)}
            className="w-full rounded-lg border border-surface-300 bg-white px-3 py-2 text-xs text-surface-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500 disabled:bg-surface-50"
          >
            <option value="">Default microphone</option>
            {devices.map((device) => <option key={device.deviceId} value={device.deviceId}>{device.label}</option>)}
          </select>
        </label> : <p className="flex-1 self-center text-[11px] text-surface-500">For a tab, enable “Share tab audio”. For native apps, choose the whole screen and system audio if offered by your browser/OS.</p>}

        <label className="flex-1 space-y-1.5 text-xs font-medium text-surface-700">
          <span>Spoken language code</span>
          <input
            aria-label="Spoken language"
            list="meeting-language-options"
            value={language}
            disabled={isRecording || isRequesting}
            onChange={(event) => onLanguageChange(event.target.value)}
            placeholder="auto"
            className="w-full rounded-lg border border-surface-300 bg-white px-3 py-2 text-xs text-surface-900 focus:border-brand-500 focus:outline-none focus:ring-1 focus:ring-brand-500 disabled:bg-surface-50"
          />
          <datalist id="meeting-language-options">
            {['auto', 'hi', 'en', 'es', 'fr', 'de', 'pt', 'ar', 'ja', 'zh', 'it', 'ru', 'ko', 'bn', 'ur', 'pa', 'ta', 'te', 'mr', 'tr', 'id', 'vi', 'th', 'sw', 'nl', 'pl', 'uk'].map(code => <option key={code} value={code} />)}
          </datalist>
          <span className="block text-[10px] font-normal text-surface-500">Use “auto” for mixed speech, or enter any Whisper language code.</span>
        </label>

        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            isLoading={isRequesting}
            disabled={isRecording}
            onClick={onStart}
            leftIcon={<Mic className="h-3.5 w-3.5" />}
          >
            Start capture
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={!isRecording && captureState !== 'error'}
            onClick={onStop}
            leftIcon={<MicOff className="h-3.5 w-3.5" />}
          >
            Stop capture
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-surface-100 pt-3 text-[11px] text-surface-500">
        <span>
          Permission: <strong className="font-semibold capitalize text-surface-700">{permissionState.replace('_', ' ')}</strong>
        </span>
        <span>
          Audio stream: <strong className="font-semibold capitalize text-surface-700">{connectionState}</strong>
        </span>
        <span>
          Transcription engine:{' '}
          <strong className="font-semibold text-surface-700">
            {transcriptionEngine === 'whisperlive' ? 'WhisperLive (local)' :
              transcriptionEngine === 'deepgram' ? 'Deepgram' :
                transcriptionEngine === 'mock' ? 'Mock (test)' :
                  transcriptionState === 'loading' ? 'Loading local model' : 'Not started'}
            {transcriptionModel && ` · ${transcriptionModel}`}
            {transcriptionState === 'ready' ? ' · ready' :
              transcriptionState === 'loading' ? ' · loading' :
                transcriptionState === 'reconnecting' ? ' · reconnecting' :
                  transcriptionState === 'error' ? ' · error' : ''}
          </strong>
        </span>
        <span>PCM16 · 16 kHz · mono</span>
        {droppedChunks > 0 && (
          <span className="text-amber-700">Dropped {droppedChunks} stale audio chunks during backpressure</span>
        )}
      </div>
      {error && <Alert variant="error">{error}</Alert>}
      {transcriptionError && <Alert variant="error">{transcriptionError}</Alert>}
    </Card>
  )
}
