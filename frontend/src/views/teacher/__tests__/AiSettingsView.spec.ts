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
      testModel: vi.fn<AiModule['aiApi']['testModel']>(),
      setDefaultModel: vi.fn<AiModule['aiApi']['setDefaultModel']>(),
      modelPrice: vi.fn<AiModule['aiApi']['modelPrice']>(),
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

const price = (model_id: string, input: number | null, output: number | null) => ({
  model_id,
  input_price_usd: input,
  output_price_usd: output,
})

describe('teacher AiSettingsView（P14）', () => {
  let wrapper: VueWrapper | undefined

  const byText = (w: VueWrapper, text: string) =>
    w.findAll('button').find((b) => b.text() === text)!
  const modelSection = (w: VueWrapper) => w.find('section[aria-labelledby=model-title]')
  const edit = async (w: VueWrapper) => {
    await byText(w, '修改').trigger('click')
    await flushPromises()
    return w.find<HTMLInputElement>('#model-id')
  }
  const passed = (model_id: string) => ({
    ok: true,
    latency_ms: 1234,
    reason: null,
    ...price(model_id, 3, 15),
  })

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
    vi.mocked(aiApi.modelPrice).mockResolvedValue(price('m1', 0.075, 0.25))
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
    expect(modelSection(w).text()).toContain('模型一')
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

  it('平常只顯示目前的模型與價格；按「修改」才出現輸入框與建議清單，「取消」放棄修改', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    const w = await mountView()
    expect(modelSection(w).text()).toContain('輸入 US$0.075／輸出 US$0.25')
    expect(w.find('#model-id').exists()).toBe(false)
    expect(modelSection(w).text()).not.toContain('建議模型')
    expect(byText(w, '儲存')).toBeUndefined()

    const input = await edit(w)
    expect(input.element.value).toBe('m1')
    expect(document.activeElement).toBe(input.element)
    expect(modelSection(w).text()).toContain('建議模型')
    // 沒有改模型就不用測試
    expect(byText(w, '測試').attributes('disabled')).toBeDefined()
    await input.setValue('a/b')
    expect(byText(w, '測試').attributes('disabled')).toBeUndefined()

    await byText(w, '取消').trigger('click')
    await flushPromises()
    expect(w.find('#model-id').exists()).toBe(false)
    expect(document.activeElement?.id).toBe('model-edit')
    expect((await edit(w)).element.value).toBe('m1')
    expect(aiApi.testModel).not.toHaveBeenCalled()
    expect(aiApi.setDefaultModel).not.toHaveBeenCalled()
  })

  it.each([
    ['沒有固定價格', async () => price('m1', null, null)],
    ['查詢失敗', () => Promise.reject(new Error('down'))],
    // 別的分頁剛換過模型：不能把新模型的價格標在舊模型上
    ['回來的是別的模型', async () => price('other', 1, 2)],
  ])('%s時顯示查不到價格', async (_name, answer) => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.modelPrice).mockImplementation(answer)
    const w = await mountView()
    expect(modelSection(w).text()).toContain('目前查不到價格')
    expect(modelSection(w).text()).not.toContain('US$')
  })

  it('模型測試通過會顯示費用，才能儲存；改了 ID 就要重測；儲存後收起並換成新模型', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.testModel).mockImplementation(async (id) => passed(id))
    const saved = { id: 'mistralai/some-model', name: 'mistralai/some-model' }
    vi.mocked(aiApi.setDefaultModel).mockImplementation(async () => {
      vi.mocked(aiApi.settings).mockResolvedValue({ ...configured, default_model: saved })
      return { default_model: saved }
    })
    const w = await mountView()
    const input = await edit(w)
    expect(byText(w, '儲存').attributes('disabled')).toBeDefined()
    await input.setValue(' mistralai/some-model ')
    expect(byText(w, '儲存').attributes('disabled')).toBeDefined()
    await byText(w, '測試').trigger('submit')
    await flushPromises()
    expect(aiApi.testModel).toHaveBeenCalledWith('mistralai/some-model')
    expect(w.text()).toContain('測試通過（1.2 秒）')
    expect(w.text()).toContain('輸入 US$3.00／輸出 US$15.00')
    expect(byText(w, '儲存').attributes('disabled')).toBeUndefined()

    await input.setValue('mistralai/other')
    expect(w.text()).not.toContain('測試通過（')
    expect(byText(w, '儲存').attributes('disabled')).toBeDefined()

    await input.setValue('mistralai/some-model')
    await byText(w, '儲存').trigger('click')
    await flushPromises()
    expect(aiApi.setDefaultModel).toHaveBeenCalledWith('mistralai/some-model')
    expect(w.find('#model-id').exists()).toBe(false)
    expect(modelSection(w).text()).toContain('預設模型已更新')
    expect(modelSection(w).text()).toContain('mistralai/some-model')
    // 測試時查到的價格直接沿用，不用再查
    expect(modelSection(w).text()).toContain('輸入 US$3.00／輸出 US$15.00')
    expect(aiApi.modelPrice).toHaveBeenCalledTimes(1)
  })

  it('儲存失敗時留在修改畫面並顯示原因，要重測才能再存', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.testModel).mockImplementation(async (id) => passed(id))
    vi.mocked(aiApi.setDefaultModel).mockRejectedValue(new Error('conflict'))
    const w = await mountView()
    await (await edit(w)).setValue('a/b')
    await byText(w, '測試').trigger('submit')
    await flushPromises()
    await byText(w, '儲存').trigger('click')
    await flushPromises()
    expect(w.find<HTMLInputElement>('#model-id').element.value).toBe('a/b')
    expect(w.find('#model-id-error').exists()).toBe(true)
    expect(byText(w, '儲存').attributes('disabled')).toBeDefined()
  })

  it('測試失敗顯示原因；格式不對不送出；沒有 key 不能修改', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.testModel).mockResolvedValue({
      ok: false,
      latency_ms: 10,
      reason: 'no_credit',
      ...price('a/b', null, null),
    })
    const w = await mountView()
    const input = await edit(w)
    await input.setValue('gpt-4o')
    await byText(w, '測試').trigger('submit')
    expect(w.text()).toContain('格式不正確')
    expect(aiApi.testModel).not.toHaveBeenCalled()
    await input.setValue('a/b')
    await byText(w, '測試').trigger('submit')
    await flushPromises()
    expect(w.text()).toContain('OpenRouter 額度不足')
    expect(byText(w, '儲存').attributes('disabled')).toBeDefined()
    w.unmount()

    vi.mocked(aiApi.settings).mockResolvedValue({ ...configured, configured: false, api_keys: [] })
    const none = await mountView()
    expect(byText(none, '修改').attributes('disabled')).toBeDefined()
    expect(none.text()).toContain('先新增 API key 才能測試模型')
  })

  it('建議模型按下只填入 ID，並各自連到 OpenRouter 的介紹頁', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue({
      ...configured,
      default_model: { id: 'a/old', name: 'a/old' },
    })
    const w = await mountView()
    const input = await edit(w)
    const about = w.find('a[aria-label^="模型一"]')
    expect(about.attributes('href')).toBe('https://openrouter.ai/m1')
    expect(about.attributes('target')).toBe('_blank')
    expect(w.text()).toContain('輸入 US$0.40／輸出 US$1.60')
    await button(w, '填入 模型一').trigger('click')
    expect(input.element.value).toBe('m1')
    expect(aiApi.testModel).not.toHaveBeenCalled()
    expect(aiApi.setDefaultModel).not.toHaveBeenCalled()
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
