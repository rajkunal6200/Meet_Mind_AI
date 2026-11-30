/**
 * Tests for the RegisterPage component.
 */

import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import RegisterPage from '@/pages/RegisterPage'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'

vi.mock('@/services/auth', () => ({
  authService: {
    register: vi.fn(),
  },
}))

describe('RegisterPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.getState().logout()
  })

  const renderComponent = () => {
    return render(
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <RegisterPage />
      </BrowserRouter>,
    )
  }

  it('renders all required registration fields', () => {
    renderComponent()
    expect(screen.getByLabelText(/full name/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^password/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^confirm password$/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /get started free/i })).toBeInTheDocument()
  })

  it('validates password matching before submitting', async () => {
    const user = userEvent.setup()
    renderComponent()

    await user.type(screen.getByLabelText(/full name/i), 'Emma Watson')
    await user.type(screen.getByLabelText(/email/i), 'emma@meetmind.ai')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPass123!')
    await user.type(screen.getByLabelText(/^confirm password$/i), 'DifferentPass123!')
    await user.click(screen.getByRole('button', { name: /get started free/i }))

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument()
    expect(authService.register).not.toHaveBeenCalled()
  })

  it('validates password length and complexity', async () => {
    const user = userEvent.setup()
    renderComponent()

    await user.type(screen.getByLabelText(/full name/i), 'Emma Watson')
    await user.type(screen.getByLabelText(/email/i), 'emma@meetmind.ai')
    await user.type(screen.getByLabelText(/^password/i), 'short')
    await user.type(screen.getByLabelText(/^confirm password$/i), 'short')
    await user.click(screen.getByRole('button', { name: /get started free/i }))

    expect(await screen.findByText(/password must be at least 8 characters/i)).toBeInTheDocument()
    expect(authService.register).not.toHaveBeenCalled()
  })

  it('submits registration successfully and logs user in', async () => {
    const user = userEvent.setup()
    const mockAuthResponse = {
      access_token: 'new-acc',
      refresh_token: 'new-ref',
      token_type: 'bearer',
      expires_in: 900,
      user: {
        id: 'u-123',
        email: 'emma@meetmind.ai',
        full_name: 'Emma Watson',
        is_active: true,
        is_verified: false,
        created_at: '2026-10-30T00:00:00Z',
      },
    }

    vi.mocked(authService.register).mockResolvedValueOnce(mockAuthResponse)

    renderComponent()

    await user.type(screen.getByLabelText(/full name/i), 'Emma Watson')
    await user.type(screen.getByLabelText(/email/i), 'emma@meetmind.ai')
    await user.type(screen.getByLabelText(/^password/i), 'ValidPass123!')
    await user.type(screen.getByLabelText(/^confirm password$/i), 'ValidPass123!')
    await user.click(screen.getByRole('button', { name: /get started free/i }))

    await waitFor(() => {
      expect(authService.register).toHaveBeenCalledWith({
        name: 'Emma Watson',
        email: 'emma@meetmind.ai',
        password: 'ValidPass123!',
        confirm_password: 'ValidPass123!',
      })
      expect(useAuthStore.getState().isAuthenticated).toBe(true)
    })
  })
})
