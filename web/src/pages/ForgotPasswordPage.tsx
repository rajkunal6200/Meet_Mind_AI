import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Brain, Mail } from 'lucide-react'
import { Alert } from '@/components/ui/Alert'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Input } from '@/components/ui/Input'
import { authService } from '@/services/auth'
import type { ApiError } from '@/types'

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [resetUrl, setResetUrl] = useState<string | null>(null)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    setIsSubmitting(true)
    setError(null)
    setMessage(null)
    setResetUrl(null)
    try {
      const response = await authService.requestPasswordReset(email.trim().toLowerCase())
      setMessage(response.message)
      setResetUrl(response.reset_url)
    } catch (err) {
      setError((err as ApiError).message || 'Could not request a password reset.')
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
          <h1 className="text-xl font-bold tracking-tight text-surface-900">Reset your password</h1>
          <p className="text-xs text-surface-500">
            Enter the email you used to create your account. When running locally without SMTP, a reset link appears here if it matches an active account; deployed email delivery needs SMTP configured.
          </p>
        </div>

        <Card padding="md" className="border-surface-200/80 shadow-card">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && <Alert variant="error">{error}</Alert>}
            {message && <Alert variant="success">{message}</Alert>}
            {resetUrl && (
              <a href={resetUrl} className="block rounded-lg border border-brand-200 bg-brand-50 p-3 text-center text-sm font-semibold text-brand-700 hover:bg-brand-100">
                Open password reset
              </a>
            )}
            {message && !resetUrl && (
              <p className="text-xs text-surface-500">
                If you are testing locally and no link appeared, check that this is the exact email used at sign-up.
              </p>
            )}
            <Input
              label="Email"
              type="email"
              placeholder="you@company.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              leftElement={<Mail className="h-4 w-4" />}
              autoComplete="email"
              required
              autoFocus
              disabled={isSubmitting}
            />
            <Button type="submit" variant="primary" size="md" className="w-full" isLoading={isSubmitting}>
              Send reset instructions
            </Button>
          </form>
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
