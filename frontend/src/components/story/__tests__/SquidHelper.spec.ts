import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { lookupsApi, type LookupMessage } from '@/api/lookups'
import SquidHelper from '../SquidHelper.vue'

vi.mock('@/api/lookups', async (importOriginal) => {
  const real = await importOriginal<typeof import('@/api/lookups')>()
  return {
    ...real,
    lookupsApi: {
      list: vi.fn<typeof real.lookupsApi.list>(),
      ask: vi.fn<typeof real.lookupsApi.ask>(),
    },
  }
})

const list = vi.mocked(lookupsApi.list)
const ask = vi.mocked(lookupsApi.ask)

function message(sender: 'ai' | 'student', content: string): LookupMessage {
  return { message_id: `${sender}-${content}`, sender, content, created_at: '2026-12-12T00:00:00Z' }
}

function setup(props: { stuck?: boolean } = {}) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return mount(SquidHelper, {
    props: { sessionId: 'sess-1', ...props },
    global: { plugins: [[VueQueryPlugin, { queryClient }]] },
    attachTo: document.body,
  })
}

describe('SquidHelper', () => {
  beforeEach(() => {
    list.mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    vi.stubGlobal('crypto', { randomUUID: vi.fn<() => string>(() => `id-${Math.random()}`) })
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.clearAllMocks()
    document.body.innerHTML = ''
  })

  it('點小魷拉出資訊框，顯示剩餘次數；再點一次收起來', async () => {
    const wrapper = setup()
    const orb = wrapper.get('.orb')
    expect(orb.attributes('aria-expanded')).toBe('false')
    await orb.trigger('click')
    await flushPromises()
    expect(orb.attributes('aria-expanded')).toBe('true')
    expect(wrapper.get('.hud').isVisible()).toBe(true)
    expect(wrapper.get('.hud').text()).toContain('查詢小幫手')
    expect(wrapper.get('.hud').text()).toContain('剩 30 / 30')
    await orb.trigger('click')
    expect(wrapper.get('.hud').isVisible()).toBe(false)
    wrapper.unmount()
  })

  it('問問題：回答出現在小魷頭上，剩餘次數更新', async () => {
    ask.mockResolvedValue({
      question: message('student', '公平是什麼意思？'),
      answer: message('ai', '大家覺得合理的分配方式。'),
      remaining: 29,
    })
    const wrapper = setup()
    await wrapper.get('.orb').trigger('click')
    await flushPromises()
    await wrapper.get('.hud input').setValue('公平是什麼意思？')
    await wrapper.get('.hud form').trigger('submit')
    await flushPromises()
    expect(ask).toHaveBeenCalledWith(
      'sess-1',
      expect.objectContaining({ content: '公平是什麼意思？', quote: null }),
    )
    expect(wrapper.get('.holo').text()).toContain('公平是什麼意思？')
    expect(wrapper.get('.holo').text()).toContain('大家覺得合理的分配方式。')
    expect(wrapper.get('.hud').text()).toContain('剩 29 / 30')
    wrapper.unmount()
  })

  it('open(引用)：帶入引用和問句', async () => {
    const wrapper = setup()
    ;(wrapper.vm as unknown as { open: (q: string) => void }).open('  公平  ')
    await flushPromises()
    expect(wrapper.get('.hud').text()).toContain('引用：「公平」')
    expect((wrapper.get('.hud input').element as HTMLInputElement).value).toBe(
      '「公平」是什麼意思？',
    )
    wrapper.unmount()
  })

  it('送出失敗：問題放回輸入框，同一個問題重送沿用同一個 request_id', async () => {
    ask.mockRejectedValueOnce(new Error('network'))
    const wrapper = setup()
    await wrapper.get('.orb').trigger('click')
    await flushPromises()
    const input = wrapper.get('.hud input')
    await input.setValue('規則是什麼？')
    await wrapper.get('.hud form').trigger('submit')
    await flushPromises()
    expect((input.element as HTMLInputElement).value).toBe('規則是什麼？')
    expect(wrapper.get('.holo').classes()).toContain('error')

    ask.mockResolvedValueOnce({
      question: message('student', '規則是什麼？'),
      answer: message('ai', '大家說好要遵守的做法。'),
      remaining: 29,
    })
    await wrapper.get('.hud form').trigger('submit')
    await flushPromises()
    const [first, second] = ask.mock.calls
    expect(second![1].request_id).toBe(first![1].request_id)
    wrapper.unmount()
  })

  it('對話結束（can_ask false）：輸入框關掉並說明原因', async () => {
    list.mockResolvedValue({ messages: [], remaining: 12, can_ask: false })
    const wrapper = setup()
    await wrapper.get('.orb').trigger('click')
    await flushPromises()
    const input = wrapper.get('.hud input')
    expect(input.attributes('disabled')).toBeDefined()
    expect(input.attributes('placeholder')).toBe('對話已結束，不能再查詢')
    wrapper.unmount()
  })

  it('卡住（stuck）時小魷亮一下並跳出提示', async () => {
    const wrapper = setup()
    expect(wrapper.get('.nudge').classes()).not.toContain('on')
    await wrapper.setProps({ stuck: true })
    expect(wrapper.get('.squid-helper').classes()).toContain('awake')
    expect(wrapper.get('.nudge').classes()).toContain('on')
    wrapper.unmount()
  })
})
