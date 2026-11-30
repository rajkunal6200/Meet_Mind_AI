/**
 * Accessible Alert notification banner component.
 */

import { type ReactNode } from 'react'
import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'
import { cn } from '@/utils/cn'

type AlertVariant = 'error' | 'success' | 'info'

interface AlertProps {
  variant?: AlertVariant
  title?: string
  children: ReactNode
  onDismiss?: () => void
  className?: string
}

const variantStyles = {
  error: {
    container: 'bg-red-50/80 border-red-200 text-red-900',
    icon: <AlertCircle className="h-4 w-4 text-red-600 flex-shrink-0" />,
  },
  success: {
    container: 'bg-emerald-50/80 border-emerald-200 text-emerald-900',
    icon: <CheckCircle2 className="h-4 w-4 text-emerald-600 flex-shrink-0" />,
  },
  info: {
    container: 'bg-brand-50/80 border-brand-200 text-brand-900',
    icon: <Info className="h-4 w-4 text-brand-600 flex-shrink-0" />,
  },
}

export function Alert({
  variant = 'error',
  title,
  children,
  onDismiss,
  className,
}: AlertProps) {
  const { container, icon } = variantStyles[variant]

  return (
    <div
      role="alert"
      className={cn(
        'relative flex items-start gap-3 rounded-lg border p-3.5 text-xs',
        'animate-fade-in transition-all',
        container,
        className,
      )}
    >
      <div className="mt-0.5">{icon}</div>
      <div className="flex-1 space-y-0.5">
        {title && <p className="font-semibold">{title}</p>}
        <div className="opacity-90">{children}</div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="rounded p-0.5 opacity-70 transition-opacity hover:opacity-100 focus:outline-none"
          aria-label="Dismiss alert"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      )}
    </div>
  )
}
