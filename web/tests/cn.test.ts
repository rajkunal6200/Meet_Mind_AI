/**
 * Tests for the cn utility function.
 */

import { describe, it, expect } from 'vitest'
import { cn } from '@/utils/cn'

describe('cn utility', () => {
  it('merges class names correctly', () => {
    expect(cn('foo', 'bar')).toBe('foo bar')
  })

  it('filters out falsy values', () => {
    expect(cn('foo', false && 'bar', null, undefined, 'baz')).toBe('foo baz')
  })

  it('handles conditional classes via objects', () => {
    expect(cn({ foo: true, bar: false })).toBe('foo')
  })

  it('deduplicates conflicting Tailwind classes', () => {
    // tailwind-merge should keep the last winning class
    expect(cn('p-4', 'p-6')).toBe('p-6')
  })

  it('handles empty input', () => {
    expect(cn()).toBe('')
  })
})
