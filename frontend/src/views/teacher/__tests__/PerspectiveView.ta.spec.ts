import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import PerspectiveView from '../PerspectiveView.vue'
import TabNav from '@/components/common/TabNav.vue'
import { coursesApi, type TaPermission } from '@/api/courses'
import { summariesApi, type TeacherSummaryResponse } from '@/api/summaries'
import { topicsApi } from '@/api/topics'

vi.mock('@/api/courses', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/courses')>()
  return {
    ...actual,
    coursesApi: {
      ...actual.coursesApi,
      topics: vi.fn<(typeof import('@/api/courses'))['coursesApi']['topics']>(),
    },
  }
})

vi.mock('@/api/summaries', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/summaries')>()
  return {
    ...actual,
    summariesApi: {
      ...actual.summariesApi,
      get: vi.fn<(typeof import('@/api/summaries'))['summariesApi']['get']>(),
      reports: vi.fn<(typeof import('@/api/summaries'))['summariesApi']['reports']>(),
      conversationStatus:
        vi.fn<(typeof import('@/api/summaries'))['summariesApi']['conversationStatus']>(),
    },
  }
})

vi.mock('@/api/topics', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/topics')>()
  return {
    ...actual,
    topicsApi: {
      ...actual.topicsApi,
      getSetup: vi.fn<(typeof import('@/api/topics'))['topicsApi']['getSetup']>(),
    },
  }
})

const TA_NOTICE = '助教不能查看全班摘要與報告'
const ALL_PERMISSIONS: TaPermission[] = [
  'edit_topics',
  'view_reports',
  'edit_summary',
  'view_members',
]

async function mountAs(
  role: 'teacher' | 'ta',
  permissions: TaPermission[] = [],
  topicStatus: TeacherSummaryResponse['topic_status'] = 'summary',
) {
  vi.mocked(coursesApi.topics).mockResolvedValue({
    course_id: 'c1',
    name: '哲學概論',
    invite_code: 'PHSP3456',
    my_role: role,
    my_permissions: permissions,
    topics: [],
  })
  vi.mocked(summariesApi.get).mockResolvedValue({
    topic_status: topicStatus,
    published_version: null,
    published_versions: [],
    summary: null,
    preparation_status: null,
  })
  // Queries that the assertions do not wait for stay pending.
  vi.mocked(summariesApi.reports).mockReturnValue(new Promise<never>(() => {}))
  vi.mocked(summariesApi.conversationStatus).mockReturnValue(new Promise<never>(() => {}))
  vi.mocked(topicsApi.getSetup).mockReturnValue(new Promise<never>(() => {}))

  const stub = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      {
        path: '/teacher/courses/:courseId/topics/:topicId',
        name: 'TeacherPerspective',
        component: PerspectiveView,
      },
      { path: '/teacher/courses/:courseId', name: 'TeacherCourse', component: stub },
      { path: '/teacher/courses', name: 'TeacherCourses', component: stub },
    ],
  })
  await router.push('/teacher/courses/c1/topics/t1')
  await router.isReady()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(PerspectiveView, {
    attachTo: document.body,
    global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
  })
  await flushPromises()
  return wrapper
}

afterEach(() => {
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

describe('PerspectiveView access by role', () => {
  it('teacher loads the class summary and reports without the assistant notice', async () => {
    const wrapper = await mountAs('teacher')
    expect(summariesApi.get).toHaveBeenCalledWith('t1')
    expect(summariesApi.reports).toHaveBeenCalledWith('t1')
    expect(wrapper.text()).not.toContain(TA_NOTICE)
    wrapper.unmount()
  })

  it('TA sees the notice and sends no summary or report requests, even with every permission', async () => {
    const wrapper = await mountAs('ta', ALL_PERMISSIONS)
    expect(summariesApi.get).not.toHaveBeenCalled()
    expect(summariesApi.reports).not.toHaveBeenCalled()
    expect(summariesApi.conversationStatus).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain(TA_NOTICE)
    expect(wrapper.text()).not.toContain('只有老師可以使用這個功能')
    wrapper.unmount()
  })

  it('TA keeps the stat tiles visible above the notice', async () => {
    const wrapper = await mountAs('ta', ALL_PERMISSIONS)
    expect(wrapper.text()).toContain('可用報告')
    expect(wrapper.text()).toContain(TA_NOTICE)
    wrapper.unmount()
  })

  it('TA keeps the tab bar above the notice', async () => {
    const wrapper = await mountAs('ta', ALL_PERMISSIONS)
    expect(wrapper.findComponent(TabNav).exists()).toBe(true)
    expect(wrapper.text()).toContain(TA_NOTICE)
    wrapper.unmount()
  })

  it('TA does not get the summary generation button', async () => {
    const wrapper = await mountAs('ta', ALL_PERMISSIONS)
    const summaryButtons = wrapper
      .findAll('button')
      .filter((b) => b.attributes('data-tab-key') === undefined && b.text().includes('摘要'))
    expect(summaryButtons).toHaveLength(0)
    wrapper.unmount()
  })
})

describe('PerspectiveView empty summary copy', () => {
  it('draft activity does not claim the dialogue has ended', async () => {
    const wrapper = await mountAs('teacher', [], 'setup')
    expect(wrapper.text()).toContain('學生探究告一段落後')
    expect(wrapper.text()).not.toContain('對話已經結束')
    wrapper.unmount()
  })

  it('closed activity says the dialogue has ended', async () => {
    const wrapper = await mountAs('teacher')
    expect(wrapper.text()).toContain('對話已經結束')
    wrapper.unmount()
  })
})
