import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  BASE_CHARS_PER_SECOND,
  MAX_LAG_MS,
  TYPEWRITER_TICK_MS,
  createTypewriter,
} from '../createTypewriter'

describe('createTypewriter', () => {
  let shown: string
  const write = (text: string) => {
    shown = text
  }

  beforeEach(() => {
    vi.useFakeTimers()
    shown = ''
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('第一個字馬上出現，之後照固定速度一個字一個字顯示', () => {
    const typer = createTypewriter(write)
    typer.push('如果條件改變了呢')
    expect(shown).toBe('如')
    // 平常速度：每秒 BASE_CHARS_PER_SECOND 個字
    vi.advanceTimersByTime(Math.ceil(1000 / BASE_CHARS_PER_SECOND) * 2 + TYPEWRITER_TICK_MS)
    expect(shown.length).toBeGreaterThan(1)
    expect(shown.length).toBeLessThan(8)
    expect('如果條件改變了呢'.startsWith(shown)).toBe(true)
    vi.advanceTimersByTime(1000)
    expect(shown).toBe('如果條件改變了呢')
  })

  it('一次收到一大段時加快，不會落後太久', () => {
    const typer = createTypewriter(write)
    const long = '字'.repeat(1000)
    typer.push(long)
    vi.advanceTimersByTime(MAX_LAG_MS / 2)
    // 平常速度半秒只有約 20 個字；加快後已經顯示很多
    expect(shown.length).toBeGreaterThan(200)
    vi.advanceTimersByTime(MAX_LAG_MS * 3)
    expect(shown).toBe(long)
  })

  it('串流中陸續收到的文字依序接上，drain 等全部顯示完', async () => {
    const typer = createTypewriter(write)
    typer.push('那如果')
    typer.push('不害怕呢？')
    let drained = false
    void typer.drain().then(() => {
      drained = true
    })
    await vi.advanceTimersByTimeAsync(50)
    expect(drained).toBe(false)
    await vi.advanceTimersByTimeAsync(2000)
    expect(shown).toBe('那如果不害怕呢？')
    expect(drained).toBe(true)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('打完之後又收到字會接著打', async () => {
    const typer = createTypewriter(write)
    typer.push('甲')
    await typer.drain()
    expect(vi.getTimerCount()).toBe(0)
    typer.push('乙丙')
    expect(shown).toBe('甲乙')
    vi.advanceTimersByTime(1000)
    expect(shown).toBe('甲乙丙')
  })

  it('不會把 emoji 切成一半', () => {
    const typer = createTypewriter(write)
    typer.push('🦑🦑🦑')
    expect(shown).toBe('🦑')
    for (let i = 0; i < 20; i++) {
      vi.advanceTimersByTime(TYPEWRITER_TICK_MS)
      expect(shown.length % 2).toBe(0)
    }
    expect(shown).toBe('🦑🦑🦑')
  })

  it('instant：收到就整段顯示', async () => {
    const typer = createTypewriter(write, { instant: true })
    typer.push('全部')
    expect(shown).toBe('全部')
    await expect(typer.drain()).resolves.toBeUndefined()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('stop：不再顯示新的字，等待中的 drain 也會結束', async () => {
    const typer = createTypewriter(write)
    typer.push('一段很長的回覆')
    const drained = typer.drain()
    typer.stop()
    await expect(drained).resolves.toBeUndefined()
    const after = shown
    typer.push('更多')
    vi.advanceTimersByTime(1000)
    expect(shown).toBe(after)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('沒有文字時 drain 直接結束', async () => {
    await expect(createTypewriter(write).drain()).resolves.toBeUndefined()
  })
})
