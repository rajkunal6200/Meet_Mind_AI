/**
 * Tests for the Badge component.
 */

import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { Badge } from '@/components/ui/Badge'

describe('Badge', () => {
  it('renders children', () => {
    render(<Badge>Healthy</Badge>)
    expect(screen.getByText('Healthy')).toBeInTheDocument()
  })

  it('applies success variant classes', () => {
    const { container } = render(<Badge variant="success">OK</Badge>)
    expect(container.firstChild).toHaveClass('bg-emerald-50')
  })

  it('applies error variant classes', () => {
    const { container } = render(<Badge variant="error">Error</Badge>)
    expect(container.firstChild).toHaveClass('bg-red-50')
  })

  it('renders dot when dot prop is true', () => {
    const { container } = render(<Badge dot>Status</Badge>)
    const dot = container.querySelector('span > span')
    expect(dot).toBeInTheDocument()
    expect(dot).toHaveClass('rounded-full')
  })

  it('does not render dot by default', () => {
    const { container } = render(<Badge>No dot</Badge>)
    // Only one child span (no nested dot span)
    expect(container.querySelector('span > span')).not.toBeInTheDocument()
  })
})
