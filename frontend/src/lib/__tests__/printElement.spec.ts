import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { printElement } from '@/lib/printElement'

const copies = () => document.querySelectorAll('body > .print-copy')

describe('printElement', () => {
  const print = vi.fn<() => void>()

  beforeEach(() => {
    vi.stubGlobal('print', print)
    document.title = 'Page title'
    document.body.innerHTML = '<main><article>Report</article><nav>Menu</nav></main>'
  })

  afterEach(() => {
    window.dispatchEvent(new Event('pointerdown'))
    vi.unstubAllGlobals()
    print.mockReset()
  })

  const report = () => document.querySelector<HTMLElement>('main article')!

  it('prints a top-level copy of the element under the given title', async () => {
    print.mockImplementation(() => {
      expect(document.title).toBe('report-2026-12-27')
      expect(copies()).toHaveLength(1)
      expect(copies()[0]!.textContent).toBe('Report')
    })
    await printElement(report(), 'report-2026-12-27')
    expect(print).toHaveBeenCalledOnce()
  })

  it('keeps the copy after afterprint because Android lays the page out later', async () => {
    await printElement(report(), 'report')
    window.dispatchEvent(new Event('afterprint'))
    expect(copies()).toHaveLength(1)
    expect(document.title).toBe('Page title')
  })

  it.each(['pointerdown', 'keydown'])('removes the copy on the next %s', async (type) => {
    const styles = document.head.querySelectorAll('style').length
    await printElement(report(), 'report')
    window.dispatchEvent(new Event(type))
    expect(copies()).toHaveLength(0)
    expect(document.title).toBe('Page title')
    expect(document.head.querySelectorAll('style')).toHaveLength(styles)
  })

  it('drops the previous copy and keeps the page title when printing again', async () => {
    await printElement(report(), 'first')
    await printElement(report(), 'second')
    expect(copies()).toHaveLength(1)
    expect(document.title).toBe('second')
    window.dispatchEvent(new Event('afterprint'))
    expect(document.title).toBe('Page title')
  })
})
