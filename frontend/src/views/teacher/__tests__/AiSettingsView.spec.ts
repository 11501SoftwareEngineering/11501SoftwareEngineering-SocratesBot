import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import AiSettingsView from '../AiSettingsView.vue'
import { aiApi, type AiSettings, type AiUsage } from '@/api/ai'
import { topicsApi } from '@/api/topics'

type AiModule = typeof import('@/api/ai')
type TopicsModule = typeof import('@/api/topics')

vi.mock('@/api/ai', async (importOriginal) => {
  const actual = await importOriginal<AiModule>()
  return {
    ...actual,
    aiApi: {
      usage: vi.fn<AiModule['aiApi']['usage']>(),
      settings: vi.fn<AiModule['aiApi']['settings']>(),
      addApiKey: vi.fn<AiModule['aiApi']['addApiKey']>(),
      orderApiKeys: vi.fn<AiModule['aiApi']['orderApiKeys']>(),
      removeApiKey: vi.fn<AiModule['aiApi']['removeApiKey']>(),
      setDefaultModel: vi.fn<AiModule['aiApi']['setDefaultModel']>(),
    },
  }
})
vi.mock('@/api/topics', async (importOriginal) => {
  const actual = await importOriginal<TopicsModule>()
  return { ...actual, topicsApi: { models: vi.fn<TopicsModule['topicsApi']['models']>() } }
})

const usage: AiUsage = {
  month: '2026-11',
  total_tokens: 1500,
  input_tokens: 1000,
  output_tokens: 500,
  request_count: 3,
  by_stage: [
    {
      stage: 'dialogue',
      request_count: 3,
      total_tokens: 1500,
      input_tokens: 1000,
      output_tokens: 500,
      cost_usd: 0.01,
    },
  ],
  cost_usd: 0.01,
  cost_source: 'estimate',
  updated_at: '2026-11-16T08:00:00Z',
}
const configured: AiSettings = {
  configured: true,
  api_keys: [
    { id: 'k1', masked_key: 'sk-...ABCD', created_at: '2026-12-01T00:00:00Z' },
    { id: 'k2', masked_key: 'sk-...EFGH', created_at: '2026-12-02T00:00:00Z' },
  ],
  default_model: { id: 'm1', name: '模型一' },
}

describe('teacher AiSettingsView（P14）', () => {
  let wrapper: VueWrapper | undefined

  const byText = (w: VueWrapper, text: string) =>
    w.findAll('button').find((b) => b.text() === text)!

  async function mountView() {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/teacher/ai-settings', name: 'TeacherAiSettings', component: AiSettingsView },
        { path: '/teacher/courses', name: 'TeacherCourses', component: { template: '<div />' } },
      ],
    })
    await router.push('/teacher/ai-settings')
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(AiSettingsView, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
      attachTo: document.body,
    })
    await flushPromises()
    return wrapper
  }

  beforeEach(() => {
    vi.mocked(aiApi.usage).mockResolvedValue(usage)
    vi.mocked(topicsApi.models).mockResolvedValue([
      {
        model_id: 'm1',
        name: '模型一',
        description: '說明',
        provider_id: 'p',
        input_price_usd: 0.4,
        output_price_usd: 1.6,
      },
    ])
  })
  afterEach(() => {
    wrapper?.unmount()
    vi.clearAllMocks()
  })

  it('顯示本月用量、各階段用量、遮罩後的 key 與目前預設模型', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    const w = await mountView()
    expect(w.text()).toContain('2026 年 11 月')
    expect(w.text()).toContain('1,500')
    expect(w.text()).toContain('已設定')
    expect(w.text()).toContain('sk-...ABCD')
    expect(w.text()).toContain('sk-...EFGH')
    expect(w.text()).toContain('目前預設')
    const dialogueRow = w.findAll('tbody tr').find((tr) => tr.text().includes('學生對話'))
    expect(dialogueRow?.text()).toContain('1,000')
    // 沒有用到的階段顯示「—」，不顯示 0
    expect(
      w
        .findAll('tbody tr')
        .find((tr) => tr.text().includes('課程設定'))
        ?.text(),
    ).toContain('—')
  })

  it('沒有 key 時顯示「尚未設定」、沒有移除按鈕，空白送出會提示', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue({
      ...configured,
      configured: false,
      api_keys: [],
    })
    const w = await mountView()
    expect(w.text()).toContain('尚未設定')
    expect(w.findAll('button').some((b) => b.text() === '移除')).toBe(false)
    await w.find('form').trigger('submit')
    expect(w.text()).toContain('請輸入 API key')
    expect(aiApi.addApiKey).not.toHaveBeenCalled()
  })

  it('輸入新的 key 後儲存', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.addApiKey).mockResolvedValue(configured)
    const w = await mountView()
    await w.find('#api-key').setValue(' sk-or-new-key-123 ')
    await w.find('form').trigger('submit')
    await flushPromises()
    expect(aiApi.addApiKey).toHaveBeenCalledWith('sk-or-new-key-123')
    expect(w.text()).toContain('API key 已新增')
  })

  const button = (w: VueWrapper, label: string) => w.find(`button[aria-label="${label}"]`)

  // jsdom 沒有版面，給每一列固定的位置：高 50、間隔 10
  async function mountKeys(n = 3) {
    const keys = Array.from({ length: n }, (_, i) => ({
      id: `k${i + 1}`,
      masked_key: `sk-...${i + 1}`,
      created_at: '2026-12-01T00:00:00Z',
    }))
    vi.mocked(aiApi.settings).mockResolvedValue({ ...configured, api_keys: keys })
    vi.mocked(aiApi.orderApiKeys).mockResolvedValue(configured)
    const w = await mountView()
    const rows = () => w.findAll('li').filter((row) => row.text().includes('sk-...'))
    rows().forEach((row, i) => {
      row.element.getBoundingClientRect = () => new DOMRect(0, i * 60, 300, 50)
    })
    const fire = async (target: EventTarget, type: string, y: number, pointerType = 'mouse') => {
      const event = new PointerEvent(type, { pointerId: 1, pointerType, clientY: y, bubbles: true })
      Object.defineProperty(event, 'pageY', { value: y })
      target.dispatchEvent(event)
      await flushPromises()
    }
    const order = () => rows().map((row) => /sk-\.\.\.(\d)/.exec(row.text())?.[1])
    return { w, rows, fire, order }
  }
  const sentOrders = () => vi.mocked(aiApi.orderApiKeys).mock.calls.map((call) => call[0])

  it('滑鼠按住整列拖曳，放開才送出完整的新順序', async () => {
    const { w, rows, fire, order } = await mountKeys()
    let finish = () => {}
    vi.mocked(aiApi.orderApiKeys).mockReturnValue(
      new Promise((resolve) => (finish = () => resolve(configured))),
    )
    await fire(rows()[2]!.element, 'pointerdown', 145)
    await fire(window, 'pointermove', 80)
    // 越過第二列的中線，第二列讓位；還沒放開，不送出
    expect(rows()[1]!.attributes('style')).toContain('translateY(60px)')
    expect(rows()[0]!.attributes('style')).toContain('translateY(0px)')
    expect(sentOrders()).toEqual([])
    await fire(window, 'pointerup', 80)
    expect(sentOrders()).toEqual([['k1', 'k3', 'k2']])
    // 後端還沒回應就先顯示新順序；回應前不能再拖
    expect(order()).toEqual(['1', '3', '2'])
    await fire(rows()[0]!.element, 'pointerdown', 25)
    await fire(window, 'pointerup', 145)
    expect(sentOrders()).toHaveLength(1)
    finish()
    await flushPromises()
    expect(w.text()).toContain('使用順序已更新')
  })

  it('拖出清單外會停在頭尾；沒有移動、按 Esc 或中斷都不送出', async () => {
    const { rows, fire, w } = await mountKeys()
    const row = () => rows()[0]!.element
    await fire(row(), 'pointerdown', 25)
    await fire(window, 'pointerup', 25)
    await fire(row(), 'pointerdown', 25)
    await fire(window, 'pointermove', 145)
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    await fire(window, 'pointerup', 145)
    await fire(row(), 'pointerdown', 25)
    await fire(window, 'pointermove', 145)
    await fire(window, 'pointercancel', 145)
    await fire(byText(w, '移除').element, 'pointerdown', 25)
    await fire(window, 'pointermove', 145)
    await fire(window, 'pointerup', 145)
    expect(sentOrders()).toEqual([])
    await fire(row(), 'pointerdown', 25)
    await fire(window, 'pointermove', 9999)
    await fire(window, 'pointerup', 9999)
    expect(sentOrders()).toEqual([['k2', 'k3', 'k1']])
  })

  it('觸控只有按把手才會拖曳，按其他地方仍可捲動頁面', async () => {
    const { rows, fire } = await mountKeys()
    await fire(rows()[0]!.element, 'pointerdown', 25, 'touch')
    await fire(window, 'pointermove', 85, 'touch')
    await fire(window, 'pointerup', 85, 'touch')
    expect(sentOrders()).toEqual([])
    await fire(rows()[0]!.find('[data-drag-handle]').element, 'pointerdown', 25, 'touch')
    await fire(window, 'pointermove', 85, 'touch')
    await fire(window, 'pointerup', 85, 'touch')
    expect(sentOrders()).toEqual([['k2', 'k1', 'k3']])
  })

  it('鍵盤在把手上按上下鍵移動，焦點跟著那一把；到頭尾就不動', async () => {
    const { rows } = await mountKeys(2)
    await rows()[0]!.find('[data-drag-handle]').trigger('keydown', { key: 'ArrowUp' })
    expect(sentOrders()).toEqual([])
    await rows()[1]!.find('[data-drag-handle]').trigger('keydown', { key: 'ArrowUp' })
    await flushPromises()
    expect(sentOrders()).toEqual([['k2', 'k1']])
    expect(document.activeElement?.getAttribute('aria-label')).toContain('sk-...2')
  })

  it('只有一把 key 時沒有把手，也不能拖曳', async () => {
    const { w, rows, fire } = await mountKeys(1)
    expect(w.find('[data-drag-handle]').exists()).toBe(false)
    expect(w.text()).not.toContain('拖曳可調整使用順序')
    await fire(rows()[0]!.element, 'pointerdown', 25)
    expect(rows()[0]!.attributes('style')).toBeUndefined()
    expect(byText(w, '移除').exists()).toBe(true)
  })

  it('移除時只移除選到的那一把', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    const w = await mountView()
    await button(w, '移除 sk-...EFGH').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('會從系統移除 sk-...EFGH')
    const confirm = [
      ...document.querySelectorAll<HTMLButtonElement>(
        '[role=alertdialog] button, [role=dialog] button',
      ),
    ]
    confirm.find((b) => b.textContent?.trim() === '移除')!.click()
    await flushPromises()
    expect(aiApi.removeApiKey).toHaveBeenCalledWith('k2')
  })

  it.each([
    [9, false],
    [10, true],
  ])('有 %i 把時，不能再新增：%s', async (length, full) => {
    vi.mocked(aiApi.settings).mockResolvedValue({
      ...configured,
      api_keys: Array.from({ length }, (_, i) => ({
        id: `k${i}`,
        masked_key: `sk-...000${i}`,
        created_at: '2026-12-01T00:00:00Z',
      })),
    })
    const w = await mountView()
    const add = w.find<HTMLButtonElement>('form button[type=submit]')
    expect(add.element.disabled).toBe(full)
  })
})
