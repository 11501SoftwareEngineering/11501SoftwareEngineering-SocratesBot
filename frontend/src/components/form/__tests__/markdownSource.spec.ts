import { describe, expect, it } from 'vitest'
import { toStoredMarkdown } from '@/components/form/markdownSource'

describe('toStoredMarkdown', () => {
  it('drops the break tag that stands in for an empty paragraph', () => {
    expect(toStoredMarkdown('**重點**：\n\n<br />\n\n第二段落')).toBe('**重點**：\n\n第二段落')
  })

  it('collapses runs of blank lines into one', () => {
    expect(toStoredMarkdown('第一段\n\n\n\n第二段')).toBe('第一段\n\n第二段')
  })

  it('drops trailing blank lines', () => {
    expect(toStoredMarkdown('第一段\n\n')).toBe('第一段')
  })

  it('keeps a break tag that is part of a sentence', () => {
    expect(toStoredMarkdown('第一行 <br /> 第二行')).toBe('第一行 <br /> 第二行')
  })
})
