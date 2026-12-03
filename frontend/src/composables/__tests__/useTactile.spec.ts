import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { playSendEffect, prefersReducedMotion, vPress } from '../useTactile'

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
