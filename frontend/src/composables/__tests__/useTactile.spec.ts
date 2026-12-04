import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { playSendEffect, prefersReducedMotion, scrollChatToEnd, vPress } from '../useTactile'

afterEach(() => vi.unstubAllGlobals())

describe('prefersReducedMotion', () => {
  it('沒有 matchMedia（jsdom）時當成減少動態，動畫不會跑', () => {
    expect(prefersReducedMotion()).toBe(true)
  })

  it('依 prefers-reduced-motion 的設定回答', () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
    )
    expect(prefersReducedMotion()).toBe(false)
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: true })),
    )
    expect(prefersReducedMotion()).toBe(true)
  })
})

describe('手感動畫在 jsdom 不會出錯', () => {
  it('v-press 的按鈕照常點擊，playSendEffect 不加任何元素', async () => {
    const onClick = vi.fn<() => void>()
    const wrapper = mount(
      defineComponent({
        directives: { press: vPress },
        setup: () => ({ onClick }),
        template: '<button v-press @click="onClick">按</button>',
      }),
    )
    await wrapper.find('button').trigger('pointerdown')
    await wrapper.find('button').trigger('pointerup')
    await wrapper.find('button').trigger('click')
    expect(onClick).toHaveBeenCalledOnce()
    playSendEffect(wrapper.find('button').element)
    expect(wrapper.find('button').element.children).toHaveLength(0)
    wrapper.unmount()
  })
})

describe('scrollChatToEnd', () => {
  /** jsdom 沒有版面，自己給整頁高度、視窗高度，並記住 scrollTop */
  function fakePage() {
    const root = document.documentElement
    let top = 0
    Object.defineProperty(root, 'scrollHeight', { configurable: true, value: 2000 })
    Object.defineProperty(root, 'clientHeight', { configurable: true, value: 500 })
    Object.defineProperty(root, 'scrollTop', {
      configurable: true,
      get: () => top,
      set: (value: number) => {
        top = Math.min(value, 1500)
      },
    })
    return root
  }

  afterEach(() => {
    document.body.style.overflow = ''
    document.body.innerHTML = ''
  })

  it('捲到整頁最底（不是把列表結尾對齊視窗底部，才不會被 sticky 輸入列擋住）', () => {
    const root = fakePage()
    const anchor = document.body.appendChild(document.createElement('div'))
    scrollChatToEnd(anchor)
    expect(root.scrollTop).toBe(1500)
  })

  it('還沒有列表結尾的元素時不動', () => {
    const root = fakePage()
    scrollChatToEnd(null)
    expect(root.scrollTop).toBe(0)
  })

  it('對話框鎖住頁面捲動、關掉之後，會再捲到最底一次', async () => {
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
      callback(0)
      return 0
    })
    const root = fakePage()
    const anchor = document.body.appendChild(document.createElement('div'))
    scrollChatToEnd(anchor)
    // 對話框打開：reka-ui 在 body 加 overflow: hidden；這時頁面停在半路
    document.body.style.overflow = 'hidden'
    await Promise.resolve()
    root.scrollTop = 900
    document.body.style.overflow = ''
    await Promise.resolve()
    expect(root.scrollTop).toBe(1500)
  })
})
