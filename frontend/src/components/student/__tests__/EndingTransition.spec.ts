import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import EndingTransition from '../EndingTransition.vue'
import SquidMascot from '@/components/common/SquidMascot.vue'
import { burstParticles, clearParticles } from '@/composables/useParticleBurst'

function allowMotion() {
  vi.stubGlobal(
    'matchMedia',
    vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
  )
}

afterEach(() => {
  clearParticles()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('SquidMascot', () => {
  it('畫出 7 條觸手，裝飾用不給螢幕閱讀器讀', () => {
    const wrapper = mount(SquidMascot, { props: { size: 110, celebrate: true } })
    const svg = wrapper.find('svg')
    expect(svg.attributes('aria-hidden')).toBe('true')
    expect(svg.attributes('height')).toBe('110')
    expect(svg.classes()).toContain('squid-celebrate')
    expect(wrapper.findAll('.squid-tent')).toHaveLength(7)
  })
})

describe('burstParticles', () => {
  it('減少動態效果時不放 canvas', () => {
    burstParticles(10, 10, { kind: 'confetti', count: 5 })
    expect(document.querySelector('canvas[data-particle-burst]')).toBeNull()
  })

  it('有動畫時放一張不擋點擊的 canvas，粒子消失後自己移除', () => {
    allowMotion()
    const frames: FrameRequestCallback[] = []
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => frames.push(cb))
    vi.stubGlobal('cancelAnimationFrame', () => undefined)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(
      new Proxy({}, { get: () => () => undefined }) as unknown as CanvasRenderingContext2D,
    )
    burstParticles(10, 10, { kind: 'bubbles', count: 3 })
    const canvas = document.querySelector<HTMLCanvasElement>('canvas[data-particle-burst]')
    expect(canvas).not.toBeNull()
    expect(canvas!.style.pointerEvents).toBe('none')
    // 每顆粒子最多活 110 格
    for (let i = 0; i < 200 && frames.length; i++) frames.shift()!(0)
    expect(document.querySelector('canvas[data-particle-burst]')).toBeNull()
  })
})

describe('EndingTransition', () => {
  it('減少動態效果時直接換頁、結束，不播轉場', () => {
    const wrapper = mount(EndingTransition)
    expect(wrapper.emitted('covered')).toHaveLength(1)
    expect(wrapper.emitted('done')).toHaveLength(1)
  })

  it('有動畫時：導魷游過去、色塊蓋滿才換頁，停一下再退開', async () => {
    allowMotion()
    vi.useFakeTimers()
    let now = 0
    const frames: FrameRequestCallback[] = []
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) => frames.push(cb))
    vi.stubGlobal('cancelAnimationFrame', () => undefined)
    vi.spyOn(performance, 'now').mockImplementation(() => now)
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    const run = (until: number) => {
      while (frames.length && now <= until) {
        now += 50
        frames.shift()!(now)
      }
    }
    const wrapper = mount(EndingTransition)
    expect(wrapper.findComponent(SquidMascot).props('swim')).toBe(true)

    run(600)
    await wrapper.vm.$nextTick()
    expect(wrapper.emitted('covered')).toBeUndefined()
    const half = wrapper.find('[data-testid="ending-cover"]').attributes('style')
    expect(half).toContain('clip-path: polygon(')

    run(1400)
    expect(wrapper.emitted('covered')).toHaveLength(1)
    expect(wrapper.emitted('done')).toBeUndefined()

    vi.advanceTimersByTime(250)
    run(3000)
    expect(wrapper.emitted('done')).toHaveLength(1)
  })
})
