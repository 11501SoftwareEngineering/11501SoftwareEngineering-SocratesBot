import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { aiApi } from '@/api/ai'
import { coursesApi } from '@/api/courses'
import { summariesApi } from '@/api/summaries'
import { topicsApi } from '@/api/topics'
import PerspectiveView from '../PerspectiveView.vue'

async function open(options: {
  hasKey: boolean
  /** 老師自己有沒有 key；共同授課老師的 key 跟這門課無關 */
  ownKey?: boolean
  stage: 'conversation' | 'summary'
}) {
  vi.spyOn(coursesApi, 'topics').mockResolvedValue({
    name: 'c',
    my_role: 'teacher',
    my_permissions: [],
    topics: [{ topic_id: 't1', title: '題目', topic_status: options.stage }],
  } as never)
  vi.spyOn(coursesApi, 'get').mockResolvedValue({
    my_role: 'teacher',
    ai_key_configured: options.hasKey,
  } as never)
  vi.spyOn(aiApi, 'settings').mockResolvedValue({
    configured: options.ownKey ?? options.hasKey,
  } as never)
  vi.spyOn(topicsApi, 'getSetup').mockRejectedValue(new Error('unused'))
  vi.spyOn(summariesApi, 'get').mockResolvedValue({
    topic_status: options.stage,
    summary: null,
    preparation_status: options.stage === 'summary' ? 'failed' : null,
  } as never)
  vi.spyOn(summariesApi, 'reports').mockRejectedValue(new Error('unused'))
  vi.spyOn(summariesApi, 'conversationStatus').mockResolvedValue({
    open_dialogue_count: 2,
  } as never)
  const end = vi.spyOn(summariesApi, 'endConversation').mockResolvedValue({} as never)
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:courseId/:topicId', component: PerspectiveView }],
  })
  await router.push('/c1/t1')
  const wrapper = mount(PerspectiveView, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }], router],
      stubs: {
        PageTitle: true,
        RouterLink: true,
        ConfirmDialog: {
          props: ['open', 'title', 'description'],
          emits: ['confirm'],
          template:
            '<div v-if="open" data-dialog>{{ title }}{{ description }}<button data-confirm @click="$emit(\'confirm\')" /></div>',
        },
      },
    },
  })
  await flushPromises()
  return { wrapper, end }
}

describe('PerspectiveView：沒有 API 金鑰', () => {
  afterEach(() => vi.restoreAllMocks())

  it.each([
    { hasKey: false, title: '沒有 API 金鑰，仍要結束對話？', text: '還有 2 位沒有結束' },
    { hasKey: true, title: '結束對話並整理全班摘要？', text: '還有 2 位學生的對話沒有結束' },
  ])('結束前的確認（hasKey: $hasKey），確認後都會結束', async ({ hasKey, title, text }) => {
    const { wrapper, end } = await open({ hasKey, stage: 'conversation' })
    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('結束對話並整理摘要'))!
      .trigger('click')
    await flushPromises()
    const dialog = wrapper.get('[data-dialog]')
    expect(dialog.text()).toContain(title)
    expect(dialog.text()).toContain(text)
    expect(end).not.toHaveBeenCalled()
    await wrapper.get('[data-confirm]').trigger('click')
    await flushPromises()
    expect(end).toHaveBeenCalledWith('t1')
    wrapper.unmount()
  })

  it.each([
    { hasKey: false, ownKey: false, text: '沒有設定 API 金鑰，無法產生報告和摘要', link: true },
    { hasKey: false, ownKey: true, text: '沒有設定 API 金鑰，無法產生報告和摘要', link: false },
    { hasKey: true, ownKey: true, text: '全班摘要整理失敗', link: false },
  ])('整理失敗的原因（hasKey: $hasKey、ownKey: $ownKey）', async ({ text, link, ...keys }) => {
    const { wrapper } = await open({ ...keys, stage: 'summary' })
    const banner = wrapper.get('[role="alert"]')
    expect(banner.text()).toContain(text)
    expect(banner.find('router-link-stub').exists()).toBe(link)
    wrapper.unmount()
  })
})
