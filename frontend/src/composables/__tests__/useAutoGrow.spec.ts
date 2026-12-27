import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref, useTemplateRef } from 'vue'

import { useAutoGrow } from '../useAutoGrow'

const MAX = 80

/** jsdom 不排版：用假的內容高度，畫面高度最多 MAX */
function setup(followEnd = false) {
  const content = { height: 30 }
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
  return { el, type }
}

describe('useAutoGrow', () => {
  afterEach(() => vi.restoreAllMocks())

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
})
