import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import ChatBubble from '../ChatBubble.vue'
import { setLocale } from '@/i18n'

function mountBubble(props: Record<string, unknown>) {
  return mount(ChatBubble, { props: { from: 'ai', ...props } })
}

describe('ChatBubble 等待中', () => {
  beforeEach(async () => {
    await setLocale('zh-TW')
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
  })
  afterEach(() => vi.useRealTimers())

  it('沒有步驟文字時顯示「導魷正在思考」，過 1 秒後才出現秒數並逐秒增加', async () => {
    const wrapper = mountBubble({ pending: true })
    expect(wrapper.get('[data-pending-label]').text()).toBe('導魷正在思考')
    expect(wrapper.find('[data-pending-seconds]').exists()).toBe(false)

    vi.advanceTimersByTime(1000)
    await wrapper.vm.$nextTick()
    expect(wrapper.get('[data-pending-seconds]').text()).toContain('1 秒')

    vi.advanceTimersByTime(4000)
    await wrapper.vm.$nextTick()
    expect(wrapper.get('[data-pending-seconds]').text()).toContain('5 秒')
  })

  it('步驟文字換了，秒數接著算，不會歸零', async () => {
    const wrapper = mountBubble({ pending: true, pendingLabel: '正在理解你的回答' })
    vi.advanceTimersByTime(3000)
    await wrapper.setProps({ pendingLabel: '正在分析' })
    expect(wrapper.get('[data-pending-label]').text()).toBe('正在分析')
    expect(wrapper.get('[data-pending-seconds]').text()).toContain('3 秒')
  })

  it('回覆開始（pending 結束）後顯示內容，計時停止', async () => {
    const wrapper = mountBubble({ pending: true })
    vi.advanceTimersByTime(2000)
    await wrapper.setProps({ pending: false })
    expect(wrapper.find('[data-pending-label]').exists()).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })
})
