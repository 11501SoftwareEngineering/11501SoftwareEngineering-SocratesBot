/**
 * 打字機效果：串流收到的文字先放進緩衝，再照穩定的速度一個字一個字顯示。
 * 純粹是畫面效果，後端照常邊生成邊送；收到的文字一個字都不會少，只是晚一點點出現。
 *
 * - 平常每秒約 BASE_CHARS_PER_SECOND 個字；一次收到一大段時自動加快，大約 MAX_LAG_MS 內追上
 *   （速度正比於還沒顯示的字數，所以是先快後慢，最後一小段回到平常速度）
 * - 依「經過的時間」決定這次要顯示幾個字：分頁在背景時計時器會變慢，回來後直接補上，不會越拖越久
 * - 第一個字收到就馬上顯示，不用等下一次計時
 * - 不會把 emoji 這類兩個 UTF-16 單位的字切成一半
 * - instant：使用者設定減少動態效果時，收到就整段顯示
 *
 * 用法：
 *   const typer = createTypewriter((shown) => (reply.content = shown), { instant: prefersReducedMotion() })
 *   typer.push('收到的片段')      // 每收到一段就呼叫
 *   await typer.drain()           // 串流結束後，等字全部打完
 *   typer.stop()                  // 失敗或離開頁面時停下來（等待中的 drain 也會結束）
 */

/** 多久檢查一次要不要多顯示幾個字 */
export const TYPEWRITER_TICK_MS = 30
/** 平常的速度：每秒幾個字 */
export const BASE_CHARS_PER_SECOND = 40
/** 緩衝累積太多時，大約多久內要追上 */
export const MAX_LAG_MS = 1500
/** 加速的時間常數：剩餘字數每過這麼久減少到約 1/e；取 MAX_LAG_MS 的三分之一，約 MAX_LAG_MS 後只剩 5% */
const CATCH_UP_MS = MAX_LAG_MS / 3

export interface Typewriter {
  /** 收到新的文字 */
  push: (text: string) => void
  /** 收到的文字全部顯示完才 resolve */
  drain: () => Promise<void>
  /** 停止，不再顯示新的字；等待中的 drain 會 resolve */
  stop: () => void
}

function isHighSurrogate(code: number) {
  return code >= 0xd800 && code <= 0xdbff
}

export function createTypewriter(
  write: (shown: string) => void,
  options: { instant?: boolean } = {},
): Typewriter {
  let target = ''
  let shown = 0
  /** 累積可以顯示、但還不到一個字的份量 */
  let budget = 0
  let lastTick = 0
  let timer: ReturnType<typeof setInterval> | undefined
  let waiters: (() => void)[] = []
  let stopped = false

  const settle = () => {
    const pending = waiters
    waiters = []
    pending.forEach((resolve) => resolve())
  }
  const halt = () => {
    clearInterval(timer)
    timer = undefined
  }

  function reveal(count: number) {
    let end = Math.min(target.length, shown + count)
    if (end < target.length && isHighSurrogate(target.charCodeAt(end - 1))) end += 1
    shown = end
    write(target.slice(0, shown))
    if (shown >= target.length) {
      halt()
      settle()
    }
  }

  function tick() {
    const now = Date.now()
    const backlog = target.length - shown
    const rate = Math.max(BASE_CHARS_PER_SECOND, (backlog * 1000) / CATCH_UP_MS)
    budget += ((now - lastTick) * rate) / 1000
    lastTick = now
    const count = Math.floor(budget)
    if (count < 1) return
    budget -= count
    reveal(count)
  }

  return {
    push(text) {
      if (stopped || !text) return
      target += text
      if (options.instant) {
        reveal(target.length - shown)
        return
      }
      if (timer !== undefined) return
      // 停下來之後又收到字（或第一次收到）：馬上顯示一個字，接著照速度跑
      lastTick = Date.now()
      budget = 0
      reveal(1)
      if (shown < target.length) timer = setInterval(tick, TYPEWRITER_TICK_MS)
    },
    drain() {
      if (stopped || shown >= target.length) return Promise.resolve()
      return new Promise((resolve) => waiters.push(resolve))
    },
    stop() {
      stopped = true
      halt()
      settle()
    },
  }
}
