import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ForgotPasswordPage from '@/pages/ForgotPasswordPage'
import ResetPasswordPage from '@/pages/ResetPasswordPage'
import { authService } from '@/services/auth'

vi.mock('@/services/auth', () => ({
  authService: {
    requestPasswordReset: vi.fn(),
    confirmPasswordReset: vi.fn(),
  },
}))

describe('password recovery pages', () => {
  beforeEach(() => vi.clearAllMocks())

  it('requests a reset link and shows the local development action', async () => {
    vi.mocked(authService.requestPasswordReset).mockResolvedValueOnce({
      message: 'If an account matches that email, password reset instructions will be sent.',
      reset_url: 'http://localhost:5173/reset-password?token=dev-token',
    })
    const user = userEvent.setup()
    render(<MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}><ForgotPasswordPage /></MemoryRouter>)

    await user.type(screen.getByLabelText(/email/i), 'person@example.com')
    await user.click(screen.getByRole('button', { name: /send reset instructions/i }))

    expect(await screen.findByText(/if an account matches/i)).toBeInTheDocument()
    expect(authService.requestPasswordReset).toHaveBeenCalledWith('person@example.com')
    expect(screen.getByRole('link', { name: /open password reset/i })).toHaveAttribute(
      'href',
      'http://localhost:5173/reset-password?token=dev-token',
    )
  })

  it('validates confirmation and submits the token with the new password', async () => {
    vi.mocked(authService.confirmPasswordReset).mockResolvedValueOnce({
      message: 'Password reset successfully. Sign in with your new password.',
    })
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/reset-password?token=one-time-token']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes>
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/login" element={<p>Password reset complete</p>} />
        </Routes>
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText(/^new password$/i), 'NewPassword123!')
    await user.type(screen.getByLabelText(/confirm new password/i), 'NewPassword123!')
    await user.click(screen.getByRole('button', { name: /reset password/i }))

    await waitFor(() => expect(authService.confirmPasswordReset).toHaveBeenCalledWith({
      token: 'one-time-token',
      password: 'NewPassword123!',
      confirm_password: 'NewPassword123!',
    }))
    expect(await screen.findByText('Password reset complete')).toBeInTheDocument()
  })

  it('does not submit mismatched passwords', async () => {
    const user = userEvent.setup()
    render(
      <MemoryRouter initialEntries={['/reset-password?token=one-time-token']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <ResetPasswordPage />
      </MemoryRouter>,
    )

    await user.type(screen.getByLabelText(/^new password$/i), 'NewPassword123!')
    await user.type(screen.getByLabelText(/confirm new password/i), 'DifferentPassword123!')
    await user.click(screen.getByRole('button', { name: /reset password/i }))

    expect(await screen.findByText(/passwords do not match/i)).toBeInTheDocument()
    expect(authService.confirmPasswordReset).not.toHaveBeenCalled()
  })
})
