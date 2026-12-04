/**
 * 一次性的粒子效果：彩帶（confetti）、泡泡（bubbles）。從 design-lab 的 shared/particles.js 移植。
 *
 * 用法：
 *   burstParticles(innerWidth / 2, innerHeight * 0.4, { kind: 'confetti', count: 70 })
 *   burstParticles(x, y, { kind: 'bubbles', count: 6, spread: 0.6 })
 *
 * - 需要時才在 body 最上層放一張不擋點擊的全畫面 canvas，粒子全部消失後自動移除，不會一直跑。
 * - 每顆粒子 1～2 秒內消失，符合 WCAG 2.2.2（自動動畫 5 秒內停止就不需要停止按鈕）。
 * - 使用者設定減少動態效果時什麼都不做。
 */
import { prefersReducedMotion } from '@/composables/useTactile'

export type BurstKind = 'confetti' | 'bubbles'

export interface BurstOptions {
  kind?: BurstKind
  count?: number
  /** 速度倍率，1 是預設 */
  spread?: number
  colors?: string[]
}

/** 品牌色（design-lab 同一組）：主色、米色、粉色、淺主色 */
export const BURST_COLORS = ['#8EB8B1', '#D4C9BA', '#D29E97', '#B9D3CE']

interface Particle {
  kind: BurstKind
  x: number
  y: number
  vx: number
  vy: number
  g: number
  r: number
  rot: number
  vr: number
  color: string
  life: number
  max: number
}

let canvas: HTMLCanvasElement | null = null
let ctx: CanvasRenderingContext2D | null = null
let particles: Particle[] = []
let frame = 0
let dpr = 1

function ensureCanvas() {
  if (canvas) return true
  canvas = document.createElement('canvas')
  canvas.setAttribute('aria-hidden', 'true')
  canvas.dataset.particleBurst = ''
  Object.assign(canvas.style, {
    position: 'fixed',
    inset: '0',
    width: '100%',
    height: '100%',
    pointerEvents: 'none',
    zIndex: '100',
  })
  ctx = canvas.getContext('2d')
  if (!ctx) {
    canvas = null
    return false
  }
  dpr = Math.min(window.devicePixelRatio || 1, 2)
  canvas.width = window.innerWidth * dpr
  canvas.height = window.innerHeight * dpr
  document.body.appendChild(canvas)
  return true
}

function teardown() {
  cancelAnimationFrame(frame)
  frame = 0
  canvas?.remove()
  canvas = null
  ctx = null
  particles = []
}

function tick() {
  if (!ctx || !canvas) return
  ctx.clearRect(0, 0, canvas.width, canvas.height)
  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i]!
    p.life++
    p.vy += p.g
    p.vx *= 0.985
    p.vy *= 0.985
    p.x += p.vx
    p.y += p.vy
    p.rot += p.vr
    const t = Math.min(1, p.life / p.max)
    ctx.globalAlpha = Math.max(0, 1 - t * t)
    ctx.save()
    ctx.translate(p.x, p.y)
    ctx.rotate(p.rot)
    if (p.kind === 'confetti') {
      ctx.fillStyle = p.color
      ctx.scale(1, Math.cos(p.life * 0.2))
      ctx.fillRect(-p.r, -p.r * 0.5, p.r * 2, p.r)
    } else {
      ctx.strokeStyle = p.color
      ctx.lineWidth = 1.5 * dpr
      ctx.beginPath()
      ctx.arc(0, 0, p.r, 0, Math.PI * 2)
      ctx.stroke()
    }
    ctx.restore()
    if (p.life >= p.max) particles.splice(i, 1)
  }
  if (particles.length) frame = requestAnimationFrame(tick)
  else teardown()
}

/** 在畫面座標 (x, y) 噴一次粒子 */
export function burstParticles(x: number, y: number, options: BurstOptions = {}) {
  if (typeof window === 'undefined' || prefersReducedMotion()) return
  const { kind = 'confetti', count = 40, spread = 1, colors = BURST_COLORS } = options
  if (!ensureCanvas()) return
  for (let i = 0; i < count; i++) {
    const a =
      kind === 'bubbles' ? -Math.PI / 2 + (Math.random() - 0.5) * 1.6 : Math.random() * Math.PI * 2
    const sp =
      (kind === 'confetti' ? 4 + Math.random() * 7 : 1.5 + Math.random() * 4) * spread * dpr
    particles.push({
      kind,
      x: x * dpr,
      y: y * dpr,
      vx: Math.cos(a) * sp,
      vy: Math.sin(a) * sp - (kind === 'confetti' ? 4 * dpr : 0),
      g: (kind === 'bubbles' ? -0.04 : 0.16) * dpr,
      r: (kind === 'confetti' ? 4 + Math.random() * 4 : 3 + Math.random() * 5) * dpr,
      rot: Math.random() * Math.PI,
      vr: (Math.random() - 0.5) * 0.3,
      color: colors[Math.floor(Math.random() * colors.length)]!,
      life: 0,
      max: 60 + Math.random() * 50,
    })
  }
  if (!frame) frame = requestAnimationFrame(tick)
}

/** 測試、離開頁面時用：立刻清掉所有粒子 */
export function clearParticles() {
  teardown()
}
