/**
 * Tests for MeetingsPage: Meeting listing, creation modal, and connect actions.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import MeetingsPage from '@/pages/MeetingsPage'
import { meetingsService } from '@/services/meetings'
import type { Meeting } from '@/types'

const mockMeetings: Meeting[] = [
  {
    id: 'meet-1111',
    title: 'Executive Sync',
    platform: 'mock',
    status: 'scheduled',
    external_meeting_id: 'mock-meet-abc1',
    meeting_url: 'https://mock.meetmind.ai/join/mock-meet-abc1',
    started_at: null,
    ended_at: null,
    created_at: new Date().toISOString(),
    participants_count: 2,
  },
  {
    id: 'meet-2222',
    title: 'Sprint Planning',
    platform: 'zoom',
    status: 'connected',
    external_meeting_id: '891-0021-9921',
    meeting_url: 'https://zoom.us/j/89100219921',
    started_at: new Date().toISOString(),
    ended_at: null,
    created_at: new Date().toISOString(),
    participants_count: 5,
  },
]

vi.mock('@/services/meetings', () => ({
  meetingsService: {
    listMeetings: vi.fn(),
    createMeeting: vi.fn(),
    connectMeeting: vi.fn(),
    disconnectMeeting: vi.fn(),
  },
}))

describe('MeetingsPage', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    vi.clearAllMocks()
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
      },
    })
    vi.mocked(meetingsService.listMeetings).mockResolvedValue(mockMeetings)
  })

  const renderComponent = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <MeetingsPage />
        </BrowserRouter>
      </QueryClientProvider>
    )
  }

  it('renders meetings with platform badges and participant counts', async () => {
    renderComponent()

    await waitFor(() => {
      expect(screen.getByText('Executive Sync')).toBeInTheDocument()
      expect(screen.getByText('Sprint Planning')).toBeInTheDocument()
    })

    expect(screen.getByText('Mock Dev')).toBeInTheDocument()
    expect(screen.getByText('Zoom')).toBeInTheDocument()
    expect(screen.getByText('2 attendees')).toBeInTheDocument()
    expect(screen.getByText('5 attendees')).toBeInTheDocument()
    expect(screen.getByText('Live Connected')).toBeInTheDocument()
  })

  it('opens create meeting modal and submits new meeting', async () => {
    const user = userEvent.setup()
    const newMeeting: Meeting = {
      id: 'meet-3333',
      title: 'Design Standup',
      platform: 'mock',
      status: 'scheduled',
      external_meeting_id: 'mock-meet-3333',
      meeting_url: 'https://mock.meetmind.ai/join/mock-meet-3333',
      started_at: null,
      ended_at: null,
      created_at: new Date().toISOString(),
      participants_count: 0,
    }
    vi.mocked(meetingsService.createMeeting).mockResolvedValue(newMeeting)

    renderComponent()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /new meeting/i })).toBeInTheDocument()
    })

    await user.click(screen.getByRole('button', { name: /new meeting/i }))

    expect(screen.getByRole('heading', { name: /create new meeting/i })).toBeInTheDocument()

    const titleInput = screen.getByLabelText(/meeting title/i)
    await user.type(titleInput, 'Design Standup')

    const submitBtn = screen.getByRole('button', { name: /^create meeting$/i })
    await user.click(submitBtn)

    await waitFor(() => {
      expect(meetingsService.createMeeting).toHaveBeenCalledWith(
        expect.objectContaining({
          title: 'Design Standup',
          platform: 'mock',
        })
      )
    })
  })

  it('handles connecting to a scheduled meeting', async () => {
    const user = userEvent.setup()
    vi.mocked(meetingsService.connectMeeting).mockResolvedValue({
      status: 'connected',
      is_connected: true,
      session_id: 'sess-1234',
      started_at: new Date().toISOString(),
      details: {},
    })

    renderComponent()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /connect bot/i })).toBeInTheDocument()
    })

    const connectBtn = screen.getByRole('button', { name: /connect bot/i })
    await user.click(connectBtn)

    await waitFor(() => {
      expect(meetingsService.connectMeeting).toHaveBeenCalledWith('meet-1111')
      expect(screen.getByText(/connected to meeting/i)).toBeInTheDocument()
    })
  })
})
