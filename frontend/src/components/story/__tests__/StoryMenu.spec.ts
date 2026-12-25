import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import StoryMenu from '../StoryMenu.vue'

function setup() {
  const wrapper = mount(StoryMenu, {
    slots: { default: '<button class="item">紀錄</button>' },
    attachTo: document.body,
  })
  const toggle = wrapper.get('[aria-expanded]')
  const isOpen = () => toggle.attributes('aria-expanded') === 'true'
  /** jsdom 的 PointerEvent 不一定有 pointerType：自己補上 */
  async function pointer(type: string, pointerType: string) {
    const event = new MouseEvent(type, { bubbles: type === 'pointerdown' })
    Object.defineProperty(event, 'pointerType', { value: pointerType })
    wrapper.element.dispatchEvent(event)
    await nextTick()
  }
  return { wrapper, toggle, isOpen, pointer }
}

describe('StoryMenu', () => {
  beforeEach(() => void vi.useFakeTimers())
  afterEach(() => {
    vi.useRealTimers()
    document.body.innerHTML = ''
  })

  it('滑鼠移上去展開，移開一下子才收起；中途移回來就不收', async () => {
    const { isOpen, pointer } = setup()
    expect(isOpen()).toBe(false)
    await pointer('pointerenter', 'mouse')
    expect(isOpen()).toBe(true)
    await pointer('pointerleave', 'mouse')
    vi.advanceTimersByTime(300)
    await pointer('pointerenter', 'mouse')
    vi.advanceTimersByTime(1000)
    await nextTick()
    expect(isOpen()).toBe(true)
    await pointer('pointerleave', 'mouse')
    vi.advanceTimersByTime(400)
    await nextTick()
    expect(isOpen()).toBe(false)
  })

  it('舞台搬動後沒有收到離開事件：滑鼠在外面移動也會收起', async () => {
    const { isOpen, pointer } = setup()
    await pointer('pointerenter', 'mouse')
    for (let i = 0; i < 5; i++) {
      const event = new MouseEvent('pointermove', { bubbles: true })
      Object.defineProperty(event, 'pointerType', { value: 'mouse' })
      document.body.dispatchEvent(event)
      vi.advanceTimersByTime(100)
    }
    await nextTick()
    expect(isOpen()).toBe(false)
  })

  it('點 ☰ 固定展開，滑鼠移開也不收；再點一次或點別的地方收起', async () => {
    const { toggle, isOpen, pointer } = setup()
    await pointer('pointerenter', 'mouse')
    await toggle.trigger('click')
    await pointer('pointerleave', 'mouse')
    vi.advanceTimersByTime(1000)
    await nextTick()
    expect(isOpen()).toBe(true)
    await toggle.trigger('click')
    expect(isOpen()).toBe(false)
    await toggle.trigger('click')
    document.body.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }))
    await nextTick()
    expect(isOpen()).toBe(false)
  })

  it('觸控：點一下就展開（不會先展開又收起），Esc 收起', async () => {
    const { toggle, isOpen, pointer } = setup()
    await pointer('pointerenter', 'touch')
    expect(isOpen()).toBe(false)
    await toggle.trigger('click')
    expect(isOpen()).toBe(true)
    await toggle.trigger('keydown', { key: 'Escape' })
    expect(isOpen()).toBe(false)
  })
})
