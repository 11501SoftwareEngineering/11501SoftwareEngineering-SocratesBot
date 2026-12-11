<script setup lang="ts">
/**
 * 對話結束、要去個人報告頁時的轉場（只有會產生報告的結束才用）。像動漫的斜向轉場：
 *
 *   進場 0 ～ 1.3 秒：導魷從左下往右上游，沿路冒泡泡，後面拖著米色、淺主色、主色三層斜向色塊把畫面蓋滿
 *   蓋滿時：emit('covered')，由呼叫的地方換到報告頁
 *   停 0.25 秒：等報告頁畫出來
 *   退場 0.7 秒：色塊照主色、淺主色、米色的順序往右上退開，露出報告頁；emit('done')
 *
 * 整段 2.3 秒，不用停止按鈕（WCAG 2.2.2）。使用者設定減少動態效果時直接 covered、done。
 * 換頁時對話頁會被拆掉，所以這個元件不放在對話頁裡，而是用 playEndingTransition() 掛在 body 上。
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'
import SquidMascot from '@/components/common/SquidMascot.vue'
import { burstParticles } from '@/composables/useParticleBurst'
import { prefersReducedMotion } from '@/composables/useTactile'

const emit = defineEmits<{ covered: []; done: [] }>()

const IN_MS = 1300
const HOLD_MS = 250
const OUT_MS = 700
const SQUID_SIZE = 140
/** 深一點的主色，導魷在淺色背景上才看得清楚 */
const SQUID_COLOR = '#72938E'
/**
 * 三層斜向色塊（動漫轉場常見的分層條紋）：最前面是米色細條、接著淺主色細條，最後是蓋滿畫面的主色。
 * lag：進場時這層的邊緣落後導魷多少（沿著對角線，px）；退場時順序反過來，主色先退、米色最後退。
 */
const LAYERS = [
  { color: '#D4C9BA', lag: 90 },
  { color: '#B9D3CE', lag: 130 },
  { color: '#8EB8B1', lag: 170 },
] as const
const STRIPE = 40
const BUBBLE_COLORS = ['#FFFFFF', '#B9D3CE', '#D29E97', '#72938E']
const EMPTY = 'polygon(0 0, 0 0, 0 0)'

const squid = ref<HTMLElement | null>(null)
const clips = ref<string[]>(LAYERS.map(() => EMPTY))
let frame = 0
let holdTimer: ReturnType<typeof setTimeout> | undefined

const easeInOut = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

/**
 * 斜向色塊：畫面上 s = x + (H - y)（從左下角量起的對角線距離）介於 tail 和 head 之間的部分。
 * 把畫面四個角用兩條斜線切，得到 clip-path 的多邊形。
 */
function band(tail: number, head: number, w: number, h: number) {
  let pts: [number, number][] = [
    [0, h],
    [w, h],
    [w, 0],
    [0, 0],
  ]
  const s = ([x, y]: [number, number]) => x + (h - y)
  const cut = (keep: (p: [number, number]) => number) => {
    const out: [number, number][] = []
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i]!
      const b = pts[(i + 1) % pts.length]!
      const ka = keep(a)
      const kb = keep(b)
      if (ka >= 0) out.push(a)
      if (ka >= 0 !== kb >= 0) {
        const t = ka / (ka - kb)
        out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
      }
    }
    pts = out
  }
  cut((p) => head - s(p))
  cut((p) => s(p) - tail)
  if (pts.length < 3) return EMPTY
  return `polygon(${pts.map(([x, y]) => `${x.toFixed(1)}px ${y.toFixed(1)}px`).join(', ')})`
}

onMounted(() => {
  if (prefersReducedMotion()) {
    emit('covered')
    emit('done')
    return
  }
  const w = window.innerWidth
  const h = window.innerHeight
  const full = w + h
  const start = performance.now()
  let lastBubble = 0

  const enter = (now: number) => {
    const elapsed = now - start
    const p = Math.min(1, elapsed / IN_MS)
    const e = easeInOut(p)
    // 導魷沿對角線從畫面外的左下游到畫面外的右上
    const head = -SQUID_SIZE + e * (full + SQUID_SIZE * 2)
    const x = head / 2
    const y = h - head / 2
    if (squid.value) squid.value.style.transform = `translate(${x}px, ${y}px)`
    clips.value = LAYERS.map((l) => band(-1, head - l.lag, w, h))
    if (elapsed - lastBubble > 50 && p < 1) {
      lastBubble = elapsed
      burstParticles(x - 35, y + 35, {
        kind: 'bubbles',
        count: 4,
        spread: 0.7,
        colors: BUBBLE_COLORS,
      })
    }
    if (p < 1) {
      frame = requestAnimationFrame(enter)
      return
    }
    clips.value = LAYERS.map(() => band(-1, full + 1, w, h))
    emit('covered')
    holdTimer = setTimeout(() => {
      const outStart = performance.now()
      const last = LAYERS.length - 1
      const leave = (t: number) => {
        const q = easeInOut(Math.min(1, (t - outStart) / OUT_MS))
        // 主色先退，淺主色、米色依序落後一條的寬度，最後一起退出畫面
        const front = q * (full + 1 + STRIPE * last)
        clips.value = LAYERS.map((_, i) => band(front - STRIPE * (last - i), full + 1, w, h))
        if (q < 1) frame = requestAnimationFrame(leave)
        else emit('done')
      }
      frame = requestAnimationFrame(leave)
    }, HOLD_MS)
  }
  frame = requestAnimationFrame(enter)
})

onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  clearTimeout(holdTimer)
})
</script>

<template>
  <div class="pointer-events-none fixed inset-0 z-[90] overflow-hidden" aria-hidden="true">
    <div
      v-for="(layer, i) in LAYERS"
      :key="layer.color"
      class="absolute inset-0"
      :style="{ background: layer.color, clipPath: clips[i] }"
      data-testid="ending-cover"
    />
    <div ref="squid" class="absolute top-0 left-0 will-change-transform">
      <!-- 導魷頭朝上，轉 45 度變成頭朝右上；以中心對齊游動路線 -->
      <div class="-translate-x-1/2 -translate-y-1/2 rotate-45">
        <SquidMascot :size="SQUID_SIZE" :color="SQUID_COLOR" swim />
      </div>
    </div>
  </div>
</template>
