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
    expect(w.text()).toContain('主要sk-...ABCD')
    expect(w.text()).toContain('備用 1sk-...EFGH')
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

  it('調整順序時送出完整的新順序；第一把不能往前、最後一把不能往後', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue(configured)
    vi.mocked(aiApi.orderApiKeys).mockResolvedValue(configured)
    const w = await mountView()
    expect(button(w, '將 sk-...ABCD 往前移').attributes('disabled')).toBeDefined()
    expect(button(w, '將 sk-...EFGH 往後移').attributes('disabled')).toBeDefined()
    await button(w, '將 sk-...EFGH 往前移').trigger('click')
    await flushPromises()
    expect(vi.mocked(aiApi.orderApiKeys).mock.calls[0]?.[0]).toEqual(['k2', 'k1'])
    expect(w.text()).toContain('使用順序已更新')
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

  it('已有 5 把時不能再新增', async () => {
    vi.mocked(aiApi.settings).mockResolvedValue({
      ...configured,
      api_keys: Array.from({ length: 5 }, (_, i) => ({
        id: `k${i}`,
        masked_key: `sk-...000${i}`,
        created_at: '2026-12-01T00:00:00Z',
      })),
    })
    const w = await mountView()
    expect(w.find('form button[type=submit]').attributes('disabled')).toBeDefined()
  })
})
