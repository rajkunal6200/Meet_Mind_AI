/**
 * Tests for IntegrationsPage: Platform catalog display and connect/disconnect controls.
 */

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import IntegrationsPage from '@/pages/IntegrationsPage'
import { integrationsService } from '@/services/integrations'
import type { ProviderCatalogItem } from '@/types'

const mockCatalog: ProviderCatalogItem[] = [
  {
    id: 'mock',
    name: 'Mock Meeting Provider',
    platform: 'mock',
    is_mock: true,
    is_connected: false,
    connected_account_email: null,
  },
  {
    id: 'zoom',
    name: 'Zoom Video Communications',
    platform: 'zoom',
    is_mock: false,
    is_connected: true,
    connected_account_email: 'zoom.user@meetmind.ai',
  },
  {
    id: 'google_meet',
    name: 'Google Meet',
    platform: 'google_meet',
    is_mock: false,
    is_connected: false,
    connected_account_email: null,
  },
  {
    id: 'microsoft_teams',
    name: 'Microsoft Teams',
    platform: 'microsoft_teams',
    is_mock: false,
    is_connected: false,
    connected_account_email: null,
  },
]

vi.mock('@/services/integrations', () => ({
  integrationsService: {
    listIntegrations: vi.fn(),
    connect: vi.fn(),
    callback: vi.fn(),
    disconnect: vi.fn(),
  },
}))

describe('IntegrationsPage', () => {
  let queryClient: QueryClient

  beforeEach(() => {
    vi.clearAllMocks()
    queryClient = new QueryClient({
      defaultOptions: {
        queries: { retry: false },
      },
    })
    vi.mocked(integrationsService.listIntegrations).mockResolvedValue(mockCatalog)
  })

  const renderComponent = () => {
    return render(
      <QueryClientProvider client={queryClient}>
        <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <IntegrationsPage />
        </BrowserRouter>
      </QueryClientProvider>
    )
  }

  it('renders provider catalog with Zoom, Google Meet, Teams, and Mock', async () => {
    renderComponent()

    await waitFor(() => {
      expect(screen.getByText('Platform Integrations')).toBeInTheDocument()
      expect(screen.getByText('Mock Meeting Provider')).toBeInTheDocument()
      expect(screen.getByText('Zoom Video Communications')).toBeInTheDocument()
      expect(screen.getByText('Google Meet')).toBeInTheDocument()
      expect(screen.getByText('Microsoft Teams')).toBeInTheDocument()
    })

    // Zoom is connected
    expect(screen.getByText('Linked: zoom.user@meetmind.ai')).toBeInTheDocument()
    // Disconnect button for Zoom
    expect(screen.getByRole('button', { name: /disconnect/i })).toBeInTheDocument()
    // Connect button for Mock
    expect(screen.getByRole('button', { name: /enable mock provider/i })).toBeInTheDocument()
  })

  it('handles mock provider connect flow', async () => {
    const user = userEvent.setup()
    vi.mocked(integrationsService.connect).mockResolvedValue({
      authorization_url: 'http://localhost:8000/api/v1/integrations/mock/callback?code=mock_code&state=mock_state',
      state: 'mock_state',
      provider: 'mock',
    })
    vi.mocked(integrationsService.callback).mockResolvedValue({})

    renderComponent()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /enable mock provider/i })).toBeInTheDocument()
    })

    const connectBtn = screen.getByRole('button', { name: /enable mock provider/i })
    await user.click(connectBtn)

    await waitFor(() => {
      expect(integrationsService.connect).toHaveBeenCalledWith('mock')
      expect(integrationsService.callback).toHaveBeenCalledWith('mock', 'mock_code', 'mock_state')
      expect(screen.getByText(/mock provider connected successfully/i)).toBeInTheDocument()
    })
  })

  it('handles provider disconnect flow', async () => {
    const user = userEvent.setup()
    vi.mocked(integrationsService.disconnect).mockResolvedValue({
      message: 'Successfully disconnected zoom.',
      provider: 'zoom',
    })

    renderComponent()

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /disconnect/i })).toBeInTheDocument()
    })

    const discBtn = screen.getByRole('button', { name: /disconnect/i })
    await user.click(discBtn)

    await waitFor(() => {
      expect(integrationsService.disconnect).toHaveBeenCalledWith('zoom')
      expect(screen.getByText(/successfully disconnected zoom/i)).toBeInTheDocument()
    })
  })
})
