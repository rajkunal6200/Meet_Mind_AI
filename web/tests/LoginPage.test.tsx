/**
 * Tests for the LoginPage component.
 */

import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import LoginPage from '@/pages/LoginPage'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'

vi.mock('@/services/auth', () => ({
  authService: {
    login: vi.fn(),
  },
}))

describe('LoginPage', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    useAuthStore.getState().logout()
  })

  const renderComponent = () => {
    return render(
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <LoginPage />
      </BrowserRouter>,
    )
  }

  it('renders email and password inputs and submit button', () => {
    renderComponent()
    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/^password/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument()
  })

  it('toggles password visibility when the eye button is clicked', async () => {
    const user = userEvent.setup()
    renderComponent()

    const passwordInput = screen.getByLabelText(/^password/i)
    expect(passwordInput).toHaveAttribute('type', 'password')

    const toggleButton = screen.getByLabelText(/show password/i)
    await user.click(toggleButton)

    expect(passwordInput).toHaveAttribute('type', 'text')
    expect(screen.getByLabelText(/hide password/i)).toBeInTheDocument()
  })

  it('shows validation errors when submitting empty fields', async () => {
    const user = userEvent.setup()
    renderComponent()

    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByText(/email address is required/i)).toBeInTheDocument()
    expect(await screen.findByText(/password is required/i)).toBeInTheDocument()
    expect(authService.login).not.toHaveBeenCalled()
  })

  it('shows validation error for invalid email format', async () => {
    const user = userEvent.setup()
    renderComponent()

    await user.type(screen.getByLabelText(/email/i), 'invalid-email')
    await user.type(screen.getByLabelText(/^password/i), 'password123')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByText(/please enter a valid email address/i)).toBeInTheDocument()
    expect(authService.login).not.toHaveBeenCalled()
  })

  it('calls authService.login and sets authentication on valid submission', async () => {
    const user = userEvent.setup()
    const mockAuthResponse = {
      access_token: 'acc-token',
      refresh_token: 'ref-token',
      token_type: 'bearer',
      expires_in: 900,
      user: {
        id: '123',
        email: 'alex@meetmind.ai',
        full_name: 'Alex Johnson',
        is_active: true,
        is_verified: false,
        created_at: '2026-10-30T00:00:00Z',
      },
    }

    vi.mocked(authService.login).mockResolvedValueOnce(mockAuthResponse)

    renderComponent()

    await user.type(screen.getByLabelText(/email/i), 'alex@meetmind.ai')
    await user.type(screen.getByLabelText(/^password/i), 'SecretPass123!')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    await waitFor(() => {
      expect(authService.login).toHaveBeenCalledWith({
        email: 'alex@meetmind.ai',
        password: 'SecretPass123!',
      })
      expect(useAuthStore.getState().isAuthenticated).toBe(true)
      expect(useAuthStore.getState().user?.email).toBe('alex@meetmind.ai')
    })
  })

  it('displays API error alert on failed login', async () => {
    const user = userEvent.setup()
    vi.mocked(authService.login).mockRejectedValueOnce({
      message: 'Invalid email or password',
      code: '401',
    })

    renderComponent()

    await user.type(screen.getByLabelText(/email/i), 'alex@meetmind.ai')
    await user.type(screen.getByLabelText(/^password/i), 'WrongPass!')
    await user.click(screen.getByRole('button', { name: /sign in/i }))

    expect(await screen.findByText(/invalid email or password/i)).toBeInTheDocument()
  })
})
