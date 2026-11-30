import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Alert } from '@/components/ui/Alert'
import { Card } from '@/components/ui/Card'
import { Spinner } from '@/components/ui/Spinner'
import { integrationsService } from '@/services/integrations'

function getErrorMessage(error: unknown): string {
  if (error instanceof Error) return error.message
  if (typeof error === 'object' && error !== null && 'message' in error) {
    const message = (error as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) return message
  }
  return 'The provider could not complete the connection.'
}

export default function IntegrationCallbackPage() {
  const { provider = '' } = useParams<{ provider: string }>()
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const handled = useRef(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (handled.current) return
    handled.current = true

    const providerError = searchParams.get('error_description') || searchParams.get('error')
    const code = searchParams.get('code')
    const state = searchParams.get('state')

    if (providerError) {
      setError(`Connection was declined or failed: ${providerError}`)
      return
    }
    if (!provider || !code || !state) {
      setError('The provider returned an incomplete callback. Please try connecting again.')
      return
    }

    integrationsService.callback(provider, code, state)
      .then(() => navigate(`/integrations?status=connected&provider=${encodeURIComponent(provider)}`, { replace: true }))
      .catch((callbackError: unknown) => setError(getErrorMessage(callbackError)))
  }, [navigate, provider, searchParams])

  return (
    <main className="mx-auto flex min-h-[65vh] max-w-xl items-center px-6 py-10">
      <Card padding="md" className="w-full space-y-4">
        {error ? (
          <>
            <Alert variant="error">{error}</Alert>
            <Link
              to="/integrations"
              className="inline-flex h-9 items-center justify-center rounded-lg bg-brand-600 px-4 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700"
            >
              Back to integrations
            </Link>
          </>
        ) : (
          <div className="flex items-center gap-3 text-sm text-surface-600" role="status" aria-live="polite">
            <Spinner />
            <span>Completing {provider.replace('_', ' ')} connection…</span>
          </div>
        )}
      </Card>
    </main>
  )
}
