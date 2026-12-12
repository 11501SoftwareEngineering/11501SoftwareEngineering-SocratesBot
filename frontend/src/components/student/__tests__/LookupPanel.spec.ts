import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import LookupPanel from '../LookupPanel.vue'
import { lookupsApi, type LookupAnswer, type LookupMessage } from '@/api/lookups'
import zhTW from '@/i18n/locales/zh-TW'

type LookupsModule = typeof import('@/api/lookups')

vi.mock('@/api/lookups', async (importOriginal) => {
  const actual = await importOriginal<LookupsModule>()
  return {
    ...actual,
    lookupsApi: {
      list: vi.fn<LookupsModule['lookupsApi']['list']>(),
      ask: vi.fn<LookupsModule['lookupsApi']['ask']>(),
    },
  }
})

// 畫面文字從語言檔拿：改字不用跟著改測試
const text = zhTW.chat.lookup
const left = (n: number) => text.remaining.replace('{n}', String(n))
const seconds = (n: number) => text.thinkingSeconds.replace('{n}', String(n))
const at = '2026-12-08T03:00:00Z'
function message(sender: 'ai' | 'student', content: string, quote?: string): LookupMessage {
  return {
    message_id: `${sender}-${content}`,
    sender,
    content,
    quote: quote ?? null,
    created_at: at,
  }
}

function mountPanel(props: { disabled?: boolean } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return mount(LookupPanel, {
    props: { sessionId: 's1', ...props },
    global: { plugins: [[VueQueryPlugin, { queryClient: client }]] },
  })
}

describe('LookupPanel（#309 查詢小幫手）', () => {
  beforeEach(() => {
    vi.mocked(lookupsApi.list).mockReset()
    vi.mocked(lookupsApi.ask).mockReset()
  })

  it('沒有紀錄時顯示說明：看不懂的地方都可以在這裡問', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    const wrapper = mountPanel()
    await flushPromises()
    expect(wrapper.text()).toContain(text.intro)
    expect(wrapper.text()).toContain(left(30))
  })

  it('選取查詢（ask）會帶著原文送出，顯示回答並更新剩餘次數', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    vi.mocked(lookupsApi.ask).mockResolvedValue({
      question: message('student', '「效益主義」在這段對話裡是什麼意思？', '效益主義'),
      answer: message('ai', '效益主義是用結果好壞來判斷對錯的想法。'),
      remaining: 29,
    })
    const wrapper = mountPanel()
    await flushPromises()

    await wrapper.vm.ask('「效益主義」在這段對話裡是什麼意思？', '  效益\n主義 ')
    await flushPromises()

    expect(lookupsApi.ask).toHaveBeenCalledWith('s1', {
      content: '「效益主義」在這段對話裡是什麼意思？',
      quote: '效益 主義',
      request_id: expect.any(String),
    })
    expect(wrapper.find('blockquote').text()).toBe('效益主義')
    expect(wrapper.text()).toContain('效益主義是用結果好壞來判斷對錯的想法。')
    expect(wrapper.text()).toContain(left(29))
  })

  it('新的查詢接在舊紀錄後面，舊紀錄不會被蓋掉、重送拿回同一組也不會重複', async () => {
    const older = [message('student', '什麼是正義？'), message('ai', '正義是…')]
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: older, remaining: 29, can_ask: true })
    const pair = {
      question: message('student', '什麼是公平？'),
      answer: message('ai', '公平是…'),
      remaining: 28,
    }
    vi.mocked(lookupsApi.ask).mockResolvedValue(pair)
    const wrapper = mountPanel()
    await flushPromises()

    await wrapper.vm.ask('什麼是公平？')
    await flushPromises()
    await wrapper.vm.ask('什麼是公平？')
    await flushPromises()

    const bubbles = wrapper.findAll('li').map((li) => li.text())
    expect(bubbles.filter((text) => text.includes('正義是…'))).toHaveLength(1)
    expect(bubbles.filter((text) => text.includes('公平是…'))).toHaveLength(1)
    expect(wrapper.text()).toContain(left(28))
  })

  it('送出失敗：問題放回輸入框，重送沿用同一個 request_id', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    vi.mocked(lookupsApi.ask)
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({
        question: message('student', '什麼是電車難題？'),
        answer: message('ai', '一個關於取捨的思想實驗。'),
        remaining: 29,
      })
    const wrapper = mountPanel()
    await flushPromises()

    await wrapper.find('textarea').setValue('什麼是電車難題？')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.text()).toContain(text.failed)
    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('什麼是電車難題？')

    await wrapper.find('form').trigger('submit')
    await flushPromises()
    const [first, second] = vi.mocked(lookupsApi.ask).mock.calls
    expect(second?.[1].request_id).toBe(first?.[1].request_id)
    expect(wrapper.text()).toContain('一個關於取捨的思想實驗。')
  })

  it('選取很長一段時以字元截到 500 字，不會把 emoji 切成一半', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    vi.mocked(lookupsApi.ask).mockRejectedValue(new Error('offline'))
    const wrapper = mountPanel()
    await flushPromises()

    await wrapper.vm.ask('這段話是什麼意思？', `${'a'.repeat(499)}😀尾巴`)
    await flushPromises()

    const sent = vi.mocked(lookupsApi.ask).mock.calls[0]?.[1].quote ?? ''
    expect(Array.from(sent)).toHaveLength(500)
    expect(sent.endsWith('😀')).toBe(true)
  })

  it('產生 request_id 失敗（例如非 HTTPS 的區網網址）也不會卡在查詢中', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    const uuid = vi.spyOn(crypto, 'randomUUID').mockImplementation(() => {
      throw new TypeError('crypto.randomUUID is not a function')
    })
    const wrapper = mountPanel()
    await flushPromises()

    await wrapper.find('textarea').setValue('什麼是正義？')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    uuid.mockRestore()

    expect(wrapper.text()).toContain(text.failed)
    expect(wrapper.find('button[type="submit"]').attributes('disabled')).toBeUndefined()
    expect(lookupsApi.ask).not.toHaveBeenCalled()
  })

  describe('等待回答（跟 #355 對話的等待畫面一樣）', () => {
    beforeEach(() => {
      // 只假造計時器和時間：flushPromises、vue-query 用的 setTimeout 照常
      vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
      vi.mocked(lookupsApi.list).mockResolvedValue({ messages: [], remaining: 30, can_ask: true })
    })
    afterEach(() => vi.useRealTimers())

    it('顯示「小幫手正在查詢」，過 1 秒後才出現秒數並逐秒增加；回答回來後計時停止', async () => {
      let answer: (value: LookupAnswer) => void = () => {}
      vi.mocked(lookupsApi.ask).mockImplementation(
        () => new Promise<LookupAnswer>((resolve) => (answer = resolve)),
      )
      const wrapper = mountPanel()
      await flushPromises()

      void wrapper.vm.ask('什麼是正義？')
      await flushPromises()
      expect(wrapper.get('[data-pending-label]').text()).toBe(text.thinking)
      expect(wrapper.get('[role="status"]').attributes('aria-label')).toBe(text.thinking)
      expect(wrapper.find('[data-pending-seconds]').exists()).toBe(false)

      vi.advanceTimersByTime(1000)
      await wrapper.vm.$nextTick()
      expect(wrapper.get('[data-pending-seconds]').text()).toContain(seconds(1))

      vi.advanceTimersByTime(4000)
      await wrapper.vm.$nextTick()
      expect(wrapper.get('[data-pending-seconds]').text()).toContain(seconds(5))

      answer({
        question: message('student', '什麼是正義？'),
        answer: message('ai', '正義是…'),
        remaining: 29,
      })
      await flushPromises()
      expect(wrapper.find('[data-pending-label]').exists()).toBe(false)
      expect(wrapper.text()).toContain('正義是…')
      expect(vi.getTimerCount()).toBe(0)
    })

    it('查詢失敗後計時停止，重送時從頭算；關掉視窗時計時也會停', async () => {
      let fail: (reason: Error) => void = () => {}
      vi.mocked(lookupsApi.ask)
        .mockImplementationOnce(
          () => new Promise<LookupAnswer>((_resolve, reject) => (fail = reject)),
        )
        .mockImplementationOnce(() => new Promise<LookupAnswer>(() => {}))
      const wrapper = mountPanel()
      await flushPromises()

      void wrapper.vm.ask('什麼是正義？')
      await flushPromises()
      vi.advanceTimersByTime(3000)
      await wrapper.vm.$nextTick()
      expect(wrapper.get('[data-pending-seconds]').text()).toContain(seconds(3))

      fail(new Error('offline'))
      await flushPromises()
      expect(wrapper.find('[data-pending-label]').exists()).toBe(false)
      expect(wrapper.text()).toContain(text.failed)
      expect(vi.getTimerCount()).toBe(0)

      // 問題已經放回輸入框，直接重送
      await wrapper.find('form').trigger('submit')
      await flushPromises()
      expect(wrapper.find('[data-pending-label]').exists()).toBe(true)
      expect(wrapper.find('[data-pending-seconds]').exists()).toBe(false)
      vi.advanceTimersByTime(1000)
      await wrapper.vm.$nextTick()
      expect(wrapper.get('[data-pending-seconds]').text()).toContain(seconds(1))

      wrapper.unmount()
      expect(vi.getTimerCount()).toBe(0)
    })
  })

  it('對話結束後只能看紀錄，不能再問', async () => {
    vi.mocked(lookupsApi.list).mockResolvedValue({
      messages: [message('student', '什麼是正義？'), message('ai', '正義是…')],
      remaining: 29,
      can_ask: false,
    })
    const wrapper = mountPanel({ disabled: true })
    await flushPromises()
    expect(wrapper.text()).toContain('正義是…')
    expect(wrapper.find('form').exists()).toBe(false)
    expect(wrapper.text()).toContain(text.closed)
  })
})
