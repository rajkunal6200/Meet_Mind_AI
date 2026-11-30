import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MicrophoneCaptureControls } from '@/components/meeting/MicrophoneCaptureControls'

const devices = [{ deviceId: 'mic-1', label: 'USB Microphone' }]

describe('MicrophoneCaptureControls', () => {
  it('shows capture off until the user starts it and exposes permission and source controls', () => {
    const onStart = vi.fn()
    const onStop = vi.fn()
    const onDeviceChange = vi.fn()
    const onSourceChange = vi.fn()
    render(
      <MicrophoneCaptureControls
        captureState="idle"
        permissionState="unknown"
        connectionState="disconnected"
        devices={devices}
        selectedDeviceId=""
        captureSource="microphone"
        droppedChunks={0}
        error={null}
        onStart={onStart}
        onStop={onStop}
        onDeviceChange={onDeviceChange}
        onSourceChange={onSourceChange}
      />,
    )
    expect(screen.getByText('Audio capture is off')).toBeInTheDocument()
    expect(screen.getByText('unknown')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'USB Microphone' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Stop capture' })).toBeDisabled()

    fireEvent.change(screen.getByLabelText('Microphone device'), { target: { value: 'mic-1' } })
    expect(onDeviceChange).toHaveBeenCalledWith('mic-1')
    fireEvent.change(screen.getByLabelText('Audio source'), { target: { value: 'browser_tab' } })
    expect(onSourceChange).toHaveBeenCalledWith('browser_tab')
    fireEvent.click(screen.getByRole('button', { name: 'Start capture' }))
    expect(onStart).toHaveBeenCalledOnce()
  })

  it('shows a recording indicator, connection status, dropped audio, and a stop control', () => {
    const onStop = vi.fn()
    render(
      <MicrophoneCaptureControls
        captureState="capturing"
        permissionState="granted"
        connectionState="reconnecting"
        devices={devices}
        selectedDeviceId="mic-1"
        droppedChunks={3}
        error="Audio connection encountered an error; reconnecting."
        onStart={vi.fn()}
        onStop={onStop}
        onDeviceChange={vi.fn()}
      />,
    )
    expect(screen.getByText('Audio capture is live')).toBeInTheDocument()
    expect(screen.getByText('reconnecting')).toBeInTheDocument()
    expect(screen.getByText(/Dropped 3 stale audio chunks/)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Audio connection encountered an error')
    expect(screen.getByRole('button', { name: 'Stop capture' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Stop capture' }))
    expect(onStop).toHaveBeenCalledOnce()
  })

  it('shows the selected local engine and model loading state', () => {
    render(
      <MicrophoneCaptureControls
        captureState="capturing"
        permissionState="granted"
        connectionState="connecting"
        devices={devices}
        selectedDeviceId="mic-1"
        droppedChunks={0}
        error={null}
        transcriptionEngine="whisperlive"
        transcriptionModel="small"
        transcriptionState="loading"
        onStart={vi.fn()}
        onStop={vi.fn()}
        onDeviceChange={vi.fn()}
      />,
    )
    expect(screen.getByText(/WhisperLive \(local\)/)).toHaveTextContent('small')
    expect(screen.getByText(/WhisperLive \(local\)/)).toHaveTextContent('loading')
  })
})
