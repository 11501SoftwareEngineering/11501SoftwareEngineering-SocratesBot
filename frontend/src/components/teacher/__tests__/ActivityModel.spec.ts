import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { topicsApi } from '@/api/topics'
import ActivityModel from '../ActivityModel.vue'

type TopicsModule = typeof import('@/api/topics')

vi.mock('@/api/topics', async (importOriginal) => {
  const actual = await importOriginal<TopicsModule>()
  return { ...actual, topicsApi: { models: vi.fn<TopicsModule['topicsApi']['models']>() } }
})

async function text(modelId: string | null) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(ActivityModel, {
    props: { modelId },
    global: { plugins: [[VueQueryPlugin, { queryClient }]] },
  })
  await flushPromises()
  return wrapper.text()
}

describe('ActivityModel', () => {
  beforeEach(() => {
    vi.mocked(topicsApi.models).mockResolvedValue([
      {
        model_id: 'a/one',
        name: '模型一',
        description: '',
        provider_id: 'p',
        input_price_usd: 1,
        output_price_usd: 1,
      },
    ])
  })

  it('建議模型顯示名稱，其他模型顯示 ID，沒有記錄時是系統預設', async () => {
    expect(await text('a/one')).toBe('使用模型：模型一')
    expect(await text('z-ai/glm')).toBe('使用模型：z-ai/glm')
    expect(await text(null)).toBe('使用模型：系統預設')
  })

  it('建議清單讀取失敗時仍顯示 ID', async () => {
    vi.mocked(topicsApi.models).mockRejectedValue(new Error('down'))
    expect(await text('a/one')).toBe('使用模型：a/one')
  })
})
