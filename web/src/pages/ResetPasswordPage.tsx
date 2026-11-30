import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Brain, Lock } from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { authService } from '@/services/auth'
import type { ApiError } from '@/types'

export default function ResetPasswordPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setError(null)
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.')
      return
    }
    if (!/\d|[!@#$%^&*(),.?":{}|<>]/.test(password)) {
      setError('Password must contain at least one number or special character.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setIsSubmitting(true)
    try {
      await authService.confirmPasswordReset({
        token,
        password,
        confirm_password: confirmPassword,
      })
      navigate('/login?reset=success', { replace: true })
    } catch (err) {
      setError((err as ApiError).message || 'This reset link is invalid or expired.')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <main className="flex min-h-[calc(100vh-3.5rem)] items-center justify-center px-4 py-12 sm:px-6 lg:px-8">
      <div className="w-full max-w-sm space-y-6">
        <div className="space-y-2 text-center">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 shadow-sm">
            <Brain className="h-5 w-5 text-white" aria-hidden="true" />
          </div>
          <h1 className="text-xl font-bold tracking-tight text-surface-900">Choose a new password</h1>
          <p className="text-xs text-surface-500">Use at least 8 characters and include a number or symbol.</p>
        </div>

        <Card padding="md" className="border-surface-200/80 shadow-card">
          {!token ? (
            <div className="space-y-4">
              <Alert variant="error">This password reset link is missing its token. Request a new link to continue.</Alert>
              <Link to="/forgot-password" className="block text-center text-sm font-medium text-brand-600 hover:underline">Request a new link</Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              {error && <Alert variant="error">{error}</Alert>}
              <Input
                label="New password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                leftElement={<Lock className="h-4 w-4" />}
                autoComplete="new-password"
                minLength={8}
                maxLength={128}
                required
                autoFocus
                disabled={isSubmitting}
              />
              <Input
                label="Confirm new password"
                type="password"
                value={confirmPassword}
                onChange={(event) => setConfirmPassword(event.target.value)}
                leftElement={<Lock className="h-4 w-4" />}
                autoComplete="new-password"
                maxLength={128}
                required
                disabled={isSubmitting}
              />
              <Button type="submit" variant="primary" size="md" className="w-full" isLoading={isSubmitting}>
                Reset password
              </Button>
            </form>
          )}
        </Card>

        <p className="text-center text-xs text-surface-500">
          <Link to="/login" className="inline-flex items-center gap-1.5 font-medium text-brand-600 hover:underline">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to sign in
          </Link>
        </p>
      </div>
    </main>
  )
}
