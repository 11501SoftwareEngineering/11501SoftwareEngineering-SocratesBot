import { onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'

/** 打字機速度：每秒顯示幾個字，不管串流一次來多少都用這個速度 */
export const TYPEWRITER_CPS = 30

/** 經過 elapsedMs 毫秒後打到第幾個字（小數）。不會超過 length，也不會往回退 */
export function typewriterAdvance(
  progress: number,
  length: number,
  elapsedMs: number,
  cps = TYPEWRITER_CPS,
): number {
  if (progress >= length) return length
  return Math.min(length, progress + (Math.max(0, elapsedMs) * cps) / 1000)
}

/**
 * 打字機：length 是目標文字的字數，typed 是現在顯示到第幾個字。
 * 目標變長（串流還在進來）時從原本的位置接著打；已經領先目標就等著。
 * instant 為 true（例如使用者設定「減少動態效果」）時文字一次顯示完。
 *
 * 用法：
 *   const tw = useTypewriter(() => chars.value.length, { instant: reducedMotion })
 *   tw.typed.value   // 目前顯示的字數
 *   tw.finish()      // 立刻顯示完
 *   tw.reset()       // 從頭打（換頁時）
 */
export function useTypewriter(
  length: MaybeRefOrGetter<number>,
  options: { cps?: number; instant?: MaybeRefOrGetter<boolean> } = {},
) {
  const typed = ref(0)
  let progress = 0
  let frameId = 0
  let lastTime = 0

  function frame(now: number) {
    frameId = 0
    const target = toValue(length)
    progress = typewriterAdvance(progress, target, lastTime ? now - lastTime : 0, options.cps)
    lastTime = now
    typed.value = Math.floor(progress)
    if (progress < target) frameId = requestAnimationFrame(frame)
  }
  function run() {
    if (frameId || progress >= toValue(length)) return
    lastTime = 0
    frameId = requestAnimationFrame(frame)
  }
  function finish() {
    cancelAnimationFrame(frameId)
    frameId = 0
    progress = toValue(length)
    typed.value = progress
  }
  function reset() {
    cancelAnimationFrame(frameId)
    frameId = 0
    progress = 0
    typed.value = 0
    if (toValue(options.instant)) finish()
    else run()
  }

  watch(
    [() => toValue(length), () => toValue(options.instant)],
    ([, instant]) => {
      if (instant) finish()
      else run()
    },
    { immediate: true },
  )
  onBeforeUnmount(() => cancelAnimationFrame(frameId))

  return { typed, finish, reset }
}
