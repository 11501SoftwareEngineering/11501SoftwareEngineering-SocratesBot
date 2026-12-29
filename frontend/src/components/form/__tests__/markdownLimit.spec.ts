import { describe, expect, it } from 'vitest'
import { withinLimit } from '@/components/form/markdownLimit'

describe('withinLimit', () => {
  it('allows growth that stays within the limit', () => {
    expect(withinLimit('abc', 'abcd', 4)).toBe(true)
  })

  it('blocks growth past the limit', () => {
    expect(withinLimit('abcd', 'abcde', 4)).toBe(false)
  })

  it('allows shrinking text that is already over the limit', () => {
    expect(withinLimit('abcdef', 'abcde', 4)).toBe(true)
  })

  it('blocks same-length edits while already over the limit', () => {
    expect(withinLimit('abcdef', 'abcdxf', 4)).toBe(false)
  })
})
