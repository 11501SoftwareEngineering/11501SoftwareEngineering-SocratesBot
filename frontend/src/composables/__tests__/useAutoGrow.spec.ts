import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref, useTemplateRef } from 'vue'

import { useAutoGrow } from '../useAutoGrow'

const MAX = 80

/** jsdom 不排版：用假的內容高度，畫面高度最多 MAX */
function setup(followEnd = false, initial = 30) {
  const content = { height: initial }
  vi.spyOn(HTMLTextAreaElement.prototype, 'scrollHeight', 'get').mockImplementation(
    () => content.height,
  )
  vi.spyOn(HTMLTextAreaElement.prototype, 'clientHeight', 'get').mockImplementation(() =>
    Math.min(content.height, MAX),
  )
  const text = ref('')
  const wrapper = mount(
    defineComponent(() => {
      const el = useTemplateRef<HTMLTextAreaElement>('el')
      useAutoGrow(el, text, () => followEnd)
      return () => h('textarea', { ref: 'el' })
    }),
  )
  const el = wrapper.element as unknown as HTMLTextAreaElement
  const type = async (height: number) => {
    content.height = height
    text.value += '字'
    await nextTick()
    await nextTick()
  }
  return { el, type, content }
}

describe('useAutoGrow', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('還沒到最高時跟著長高，不出現捲軸', async () => {
    const { el, type } = setup()
    await type(60)
    expect(el.style.height).toBe('60px')
    expect(el.style.overflowY).toBe('hidden')
  })

  it('超過最高才可以捲動，刪短後捲軸消失', async () => {
    const { el, type } = setup()
    await type(200)
    expect(el.style.overflowY).toBe('auto')
    await type(40)
    expect(el.style.overflowY).toBe('hidden')
  })

  it('打字時留在原本的捲動位置；語音輸入時捲到最下面', async () => {
    const typing = setup()
    typing.el.scrollTop = 25
    await typing.type(200)
    expect(typing.el.scrollTop).toBe(25)
    vi.restoreAllMocks()
    const voice = setup(true)
    await voice.type(200)
    expect(voice.el.scrollTop).toBe(200)
  })

  it('藏著的時候掛上：每次重新顯示都重新計算高度', () => {
    let notify = (_width: number) => {}
    vi.stubGlobal(
      'ResizeObserver',
      class {
        constructor(callback: (entries: unknown[]) => void) {
          notify = (width) => callback([{ contentRect: { width } }])
        }
        observe() {}
        disconnect() {}
      },
    )
    const { el, content } = setup(false, 0)
    expect(el.style.height).toBe('0px')
    content.height = 36
    notify(300)
    expect(el.style.height).toBe('36px')

    // 收起再打開，寬度一樣也要重算
    notify(0)
    content.height = 60
    notify(300)
    expect(el.style.height).toBe('60px')
  })
})
