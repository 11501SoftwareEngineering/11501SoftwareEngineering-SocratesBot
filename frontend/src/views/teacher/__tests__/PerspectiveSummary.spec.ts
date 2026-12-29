import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { coursesApi } from '@/api/courses'
import { summariesApi, type ClassSummary, type TeacherSummaryResponse } from '@/api/summaries'
import { topicsApi } from '@/api/topics'
import PerspectiveView from '../PerspectiveView.vue'

const summaryOf = (version: number, overview: string, extra: Partial<ClassSummary> = {}) => ({
  summary_id: `s${version}`,
  version,
  summary_status: 'draft' as const,
  overview,
  viewpoint_summary: '總結',
  denominator: 2,
  groups: [],
  ungrouped_report_ids: [],
  ...extra,
})

/** 後端目前的狀態；測試直接改它，再等輪詢讀到 */
let server: TeacherSummaryResponse
let wrapper: VueWrapper

async function open(path = '/c1/t1') {
  vi.spyOn(coursesApi, 'topics').mockResolvedValue({
    name: 'c',
    my_role: 'teacher',
    my_permissions: [],
    topics: [{ topic_id: 't1', title: '題目', topic_status: 'summary' }],
  } as never)
  vi.spyOn(coursesApi, 'get').mockResolvedValue({
    my_role: 'teacher',
    ai_key_configured: true,
  } as never)
  vi.spyOn(topicsApi, 'getSetup').mockRejectedValue(new Error('unused'))
  vi.spyOn(summariesApi, 'get').mockImplementation(async () => ({ ...server }))
  vi.spyOn(summariesApi, 'reports').mockImplementation(
    async () =>
      ({
        class_size: 2,
        completed_count: 2,
        ready_count: 2,
        processing_count: 0,
        failed_count: 0,
        reports: [],
      }) as never,
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/:courseId/:topicId', component: PerspectiveView },
      { path: '/', name: 'TeacherCourses', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  wrapper = mount(PerspectiveView, {
    global: {
      plugins: [
        [
          VueQueryPlugin,
          { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
        ],
        router,
      ],
      stubs: {
        PageTitle: true,
        RouterLink: true,
        DonutChart: true,
        MarkdownEditor: true,
        ConfirmDialog: {
          props: ['open', 'title', 'description', 'error'],
          emits: ['confirm', 'update:open'],
          template:
            '<div v-if="open" data-dialog>{{ title }}{{ description }}<slot />{{ error }}<button data-confirm @click="$emit(\'confirm\')" /></div>',
        },
      },
    },
  })
  await flushPromises()
  return router
}

const button = (label: string) => wrapper.findAll('button').find((b) => b.text().includes(label))
async function click(label: string) {
  const found = button(label)
  if (!found) throw new Error(`沒有「${label}」按鈕`)
  await found.trigger('click')
  await flushPromises()
}
async function poll() {
  await vi.advanceTimersByTimeAsync(3000)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  server = {
    topic_status: 'summary',
    published_version: null,
    published_versions: [],
    summary: summaryOf(1, '第一份草稿'),
    preparation_status: 'ready',
  }
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

function mockGenerate() {
  return vi.spyOn(summariesApi, 'generate').mockImplementation(async () => {
    server = { ...server, preparation_status: 'pending' }
    // 跟後端一樣：回應裡沒有摘要
    return { ...server, summary: null }
  })
}

describe('重新整理全班摘要', () => {
  it('整理中草稿留著但不能改；完成後通知', async () => {
    const generate = mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await click('重新整理摘要')
    expect(generate).toHaveBeenCalledWith('t1', undefined)
    expect(wrapper.text()).toContain('AI 正在重新產生全班摘要')
    expect(wrapper.text()).toContain('還沒儲存的文字')
    expect(wrapper.find('section textarea[maxlength="8000"]:not(:disabled)').exists()).toBe(false)
    expect(button('整理中')!.element.disabled).toBe(true)
    expect(wrapper.text()).not.toContain('新的草稿已經產生好了')

    server = { ...server, summary: summaryOf(1, '第二份草稿'), preparation_status: 'ready' }
    await poll()
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    expect(wrapper.text()).not.toContain('AI 正在重新產生全班摘要')
    expect(wrapper.find('textarea').element.value).toBe('第二份草稿')
  })

  it('新草稿的文字和原本一樣，也會取代還沒儲存的文字', async () => {
    mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await click('重新整理摘要')
    server = { ...server, preparation_status: 'ready' }
    await poll()
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    expect(wrapper.find('textarea').element.value).toBe('第一份草稿')
  })

  it('整理失敗：還沒儲存的文字還在，可以繼續改', async () => {
    mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await click('重新整理摘要')
    server = { ...server, preparation_status: 'failed' }
    await poll()
    expect(wrapper.text()).toContain('全班摘要整理失敗')
    expect(wrapper.text()).not.toContain('新的草稿已經產生好了')
    expect(wrapper.find('textarea').element.value).toBe('還沒儲存的文字')
  })
})
