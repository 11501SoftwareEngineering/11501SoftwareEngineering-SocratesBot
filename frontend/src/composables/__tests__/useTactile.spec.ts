import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import {
  followChatToEnd,
  playSendEffect,
  popIcon,
  popIn,
  prefersReducedMotion,
  scrollChatToEnd,
  shake,
  tween,
  vCountUp,
  vPress,
} from '../useTactile'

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

describe('全站手感工具在 jsdom 不會出錯', () => {
  it('popIn、shake、popIcon 不留下行內樣式；元素不存在時也不出錯', () => {
    const el = document.createElement('div')
    popIn(el)
    popIn(el, false)
    shake(el)
    popIcon(el)
    expect(el.getAttribute('style')).toBeNull()
    popIn(null)
    shake(undefined)
    popIcon(null)
  })

  it('減少動態時 tween 直接跑到終點', () => {
    const values: number[] = []
    tween(0.8, (p) => values.push(p))
    expect(values).toEqual([1])
  })
})

describe('v-count-up', () => {
  const countUp = (text: string) =>
    defineComponent({
      directives: { countUp: vCountUp },
      props: { value: { type: String, default: text } },
      template: '<p v-count-up>{{ value }}</p>',
    })

  it('減少動態時直接顯示原本的文字', () => {
    const wrapper = mount(countUp('3/12'))
    expect(wrapper.text()).toBe('3/12')
  })

  /** 允許動畫，並把 requestAnimationFrame 收進陣列，由測試自己一格一格推進；取消時清空 */
  function fakeFrames() {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
    )
    const frames: FrameRequestCallback[] = []
    vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => {
      frames.push(callback)
      return frames.length
    })
    vi.stubGlobal('cancelAnimationFrame', () => frames.splice(0))
    return frames
  }

  it('有動畫時從 0 數上去，只數第一個整數，最後是原本的文字', () => {
    const frames = fakeFrames()
    const wrapper = mount(countUp('8/12'))
    frames.shift()?.(0)
    expect(wrapper.text()).toBe('0/12')
    frames.shift()?.(400)
    expect(wrapper.text()).toMatch(/^[1-7]\/12$/)
    frames.shift()?.(800)
    expect(wrapper.text()).toBe('8/12')
    expect(frames).toHaveLength(0)
  })

  it('一開始是載入中的「—」：數字第一次出現時才數，之後資料更新不再重數', async () => {
    const frames = fakeFrames()
    const wrapper = mount(countUp('—'))
    expect(frames).toHaveLength(0)
    await wrapper.setProps({ value: '8/10' })
    expect(wrapper.text()).toBe('0/10')
    frames.shift()?.(0)
    frames.shift()?.(800)
    expect(wrapper.text()).toBe('8/10')
    await wrapper.setProps({ value: '9/10' })
    expect(wrapper.text()).toBe('9/10')
    expect(frames).toHaveLength(0)
  })

  it('數到一半資料變了：停下來，顯示新的值', async () => {
    const frames = fakeFrames()
    const wrapper = mount(countUp('8'))
    frames.shift()?.(0)
    expect(wrapper.text()).toBe('0')
    await wrapper.setProps({ value: '9' })
    expect(wrapper.text()).toBe('9')
    expect(frames).toHaveLength(0)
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

  describe('followChatToEnd', () => {
    function openChat() {
      const root = fakePage()
      const anchor = document.body.appendChild(document.createElement('div'))
      scrollChatToEnd(anchor)
      const userScrollsTo = (top: number) => {
        root.scrollTop = top
        window.dispatchEvent(new Event('scroll'))
      }
      return { root, anchor, userScrollsTo }
    }

    it('停在最底時跟著新內容捲', () => {
      const { root, anchor } = openChat()
      Object.defineProperty(root, 'scrollHeight', { configurable: true, value: 1900 })
      root.scrollTop = 1400
      window.dispatchEvent(new Event('scroll'))
      Object.defineProperty(root, 'scrollHeight', { configurable: true, value: 2000 })
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(1500)
    })

    it('使用者往上捲之後不拉回底部，只捲一點點也一樣', () => {
      const { root, anchor, userScrollsTo } = openChat()
      userScrollsTo(1490)
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(1490)
      userScrollsTo(600)
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(600)
    })

    it('scroll 事件還沒發出來就更新內容，也不拉回', () => {
      const { root, anchor } = openChat()
      root.scrollTop = 900
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(900)
    })

    it('自己捲回最底後繼續跟', () => {
      const { root, anchor, userScrollsTo } = openChat()
      userScrollsTo(600)
      userScrollsTo(1000)
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(1000)
      userScrollsTo(1480)
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(1500)
    })

    it('送出新訊息（scrollChatToEnd）一定捲到底，之後繼續跟', () => {
      const { root, anchor, userScrollsTo } = openChat()
      userScrollsTo(600)
      scrollChatToEnd(anchor)
      expect(root.scrollTop).toBe(1500)
      followChatToEnd(anchor)
      expect(root.scrollTop).toBe(1500)
    })

    it('平滑捲動途中往上捲：之後的補捲取消', () => {
      vi.useFakeTimers()
      vi.stubGlobal('matchMedia', () => ({ matches: false }))
      const scrollTo = vi.fn<(options: ScrollToOptions) => void>()
      vi.stubGlobal('scrollTo', scrollTo)
      const { root, anchor, userScrollsTo } = openChat()
      userScrollsTo(500)
      scrollChatToEnd(anchor)
      expect(scrollTo).toHaveBeenCalledTimes(1)
      userScrollsTo(700)
      userScrollsTo(650)
      vi.advanceTimersByTime(1000)
      followChatToEnd(anchor)
      expect(scrollTo).toHaveBeenCalledTimes(1)
      expect(root.scrollTop).toBe(650)
      vi.useRealTimers()
    })
  })
})
