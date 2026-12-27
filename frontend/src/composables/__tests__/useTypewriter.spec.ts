import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'
import { TYPEWRITER_CPS, typewriterAdvance, useTypewriter } from '../useTypewriter'

describe('typewriterAdvance', () => {
  it('每秒 30 字，不管串流一次來多少', () => {
    expect(TYPEWRITER_CPS).toBe(30)
    expect(typewriterAdvance(0, 100, 1000)).toBeCloseTo(30)
    expect(typewriterAdvance(10, 100, 500)).toBeCloseTo(25)
  })

  it('不會超過目標長度（串流慢時等文字進來），也不會往回退', () => {
    expect(typewriterAdvance(8, 10, 1000)).toBe(10)
    expect(typewriterAdvance(10, 10, 1000)).toBe(10)
    expect(typewriterAdvance(12, 10, 1000)).toBe(10)
    expect(typewriterAdvance(5, 100, -50)).toBe(5)
  })
})

describe('useTypewriter', () => {
  let now = 0
  let queued: FrameRequestCallback | null = null

  beforeEach(() => {
    now = 0
    queued = null
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => {
      queued = cb
      return 1
    })
    vi.stubGlobal('cancelAnimationFrame', () => {
      queued = null
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  /** 讓時間過去 ms 毫秒（每 100ms 一個 frame） */
  function elapse(ms: number) {
    for (let t = 0; t < ms; t += 100) {
      const cb = queued
      if (!cb) return
      queued = null
      now += 100
      cb(now)
    }
  }

  it('依固定速度打字，文字變長時接著打', async () => {
    const length = ref(60)
    const tw = useTypewriter(length)
    elapse(100) // 第一個 frame 只記時間
    elapse(1000)
    expect(tw.typed.value).toBe(30)
    length.value = 90
    await nextTick()
    elapse(3000)
    expect(tw.typed.value).toBe(90)
  })

  it('領先文字時等著，文字來了才繼續', async () => {
    const length = ref(10)
    const tw = useTypewriter(length)
    elapse(100)
    elapse(2000)
    expect(tw.typed.value).toBe(10)
    expect(queued).toBeNull()
    length.value = 40
    await nextTick()
    elapse(100)
    elapse(500)
    expect(tw.typed.value).toBe(25)
  })

  it('finish 立刻顯示完，reset 從頭打', () => {
    const tw = useTypewriter(() => 50)
    elapse(200)
    tw.finish()
    expect(tw.typed.value).toBe(50)
    tw.reset()
    expect(tw.typed.value).toBe(0)
    elapse(100)
    elapse(1000)
    expect(tw.typed.value).toBe(30)
  })

  it('instant（減少動態效果）一次顯示完', async () => {
    const length = ref(80)
    const tw = useTypewriter(length, { instant: true })
    expect(tw.typed.value).toBe(80)
    length.value = 120
    await nextTick()
    expect(tw.typed.value).toBe(120)
  })
})
