/**
 * LoginPage: Premium SaaS authentication page for MeetMind AI.
 */

import { useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { Brain, Eye, EyeOff, Lock, Mail } from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { authService } from '@/services/auth'
import { useAuthStore } from '@/stores/authStore'
import type { ApiError } from '@/types'

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const setAuth = useAuthStore((s) => s.setAuth)

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)

  const [errors, setErrors] = useState<{ email?: string; password?: string }>({})
  const [generalError, setGeneralError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const validate = (): boolean => {
    const newErrors: { email?: string; password?: string } = {}

    if (!email.trim()) {
      newErrors.email = 'Email address is required'
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      newErrors.email = 'Please enter a valid email address'
    }

    if (!password) {
      newErrors.password = 'Password is required'
    }

    setErrors(newErrors)
    return Object.keys(newErrors).length === 0
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setGeneralError(null)

    if (!validate()) return

    setIsSubmitting(true)
    try {
      const response = await authService.login({
        email: email.trim().toLowerCase(),
        password,
      })

      setAuth(
        {
          access_token: response.access_token,
          refresh_token: response.refresh_token,
          token_type: response.token_type,
          expires_in: response.expires_in,
        },
        response.user,
      )

      const destination = (location.state as { from?: Location })?.from?.pathname || '/'
      navigate(destination, { replace: true })
    } catch (err) {
      const apiError = err as ApiError
      setGeneralError(apiError.message || 'Invalid email or password')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-[calc(100vh-3.5rem)] items-center justify-center px-4 py-12 sm:px-6 lg:px-8">
      <div className="w-full max-w-sm space-y-6">
        {/* Header */}
        <div className="text-center space-y-2">
          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 shadow-sm">
            <Brain className="h-5 w-5 text-white" aria-hidden="true" />
          </div>
          <h1 className="text-xl font-bold tracking-tight text-surface-900">
            Welcome back to MeetMind
          </h1>
          <p className="text-xs text-surface-500">
            Sign in to access your meeting transcripts and AI insights
          </p>
        </div>

        {/* Form Card */}
        <Card padding="md" className="border-surface-200/80 shadow-card">
          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            {generalError && (
              <Alert variant="error" onDismiss={() => setGeneralError(null)}>
                {generalError}
              </Alert>
            )}

            <Input
              label="Email"
              type="email"
              placeholder="you@company.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              error={errors.email}
              leftElement={<Mail className="h-4 w-4" />}
              autoComplete="email"
              disabled={isSubmitting}
              autoFocus
            />

            <Input
              label="Password"
              type={showPassword ? 'text' : 'password'}
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              error={errors.password}
              leftElement={<Lock className="h-4 w-4" />}
              rightElement={
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="rounded p-1 text-surface-400 hover:text-surface-600 focus:outline-none"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              }
              autoComplete="current-password"
              disabled={isSubmitting}
            />

            <div className="flex justify-end -mt-2">
              <Link to="/forgot-password" className="text-xs font-medium text-brand-600 hover:underline">
                Forgot password?
              </Link>
            </div>

            {searchParams.get('reset') === 'success' && (
              <Alert variant="success">Your password has been reset. Sign in with your new password.</Alert>
            )}

            <Button
              type="submit"
              variant="primary"
              size="md"
              className="w-full"
              isLoading={isSubmitting}
            >
              Sign In
            </Button>
          </form>
        </Card>

        {/* Footer */}
        <p className="text-center text-xs text-surface-500">
          Don't have an account?{' '}
          <Link
            to="/register"
            className="font-medium text-brand-600 underline-offset-4 hover:underline"
          >
            Create an account
          </Link>
        </p>
      </div>
    </div>
  )
}
