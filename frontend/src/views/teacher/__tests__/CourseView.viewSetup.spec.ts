import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import CourseView from '../CourseView.vue'
import { coursesApi, type TaPermission, type TopicListItem } from '@/api/courses'

type Api = (typeof import('@/api/courses'))['coursesApi']

vi.mock('@/api/courses', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/courses')>()
  return {
    ...actual,
    coursesApi: {
      get: vi.fn<Api['get']>(),
      topics: vi.fn<Api['topics']>(),
      members: vi.fn<Api['members']>().mockResolvedValue([]),
    },
  }
})

const topics: TopicListItem[] = [
  {
    topic_id: 't-draft',
    title: '草稿活動',
    description: null,
    topic_status: 'setup',
    age_band: null,
    max_turns: null,
  },
  {
    topic_id: 't-pub',
    title: '已發布活動',
    description: null,
    topic_status: 'conversation',
    age_band: null,
    max_turns: null,
    answered_count: 1,
    student_count: 3,
  },
]

async function mountAs(role: 'teacher' | 'ta', permissions: TaPermission[] = []) {
  vi.mocked(coursesApi.get).mockResolvedValue({
    course_id: 'c1',
    name: '哲學概論',
    description: '',
    teacher_name: '王老師',
    my_role: role,
    my_permissions: permissions,
    invite_code: 'PHSP3456',
  })
  vi.mocked(coursesApi.topics).mockResolvedValue({
    course_id: 'c1',
    name: '哲學概論',
    invite_code: 'PHSP3456',
    my_role: role,
    my_permissions: permissions,
    topics,
  })

  const stub = { template: '<div />' }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/teacher/courses', name: 'TeacherCourses', component: stub },
      { path: '/teacher/courses/:courseId', name: 'TeacherCourse', component: CourseView },
      { path: '/teacher/new/:courseId', name: 'TeacherNewActivity', component: stub },
      {
        path: '/teacher/courses/:courseId/topics/:topicId/setup',
        name: 'TeacherActivitySetup',
        component: stub,
      },
      {
        path: '/teacher/courses/:courseId/topics/:topicId',
        name: 'TeacherPerspective',
        component: stub,
      },
    ],
  })
  await router.push('/teacher/courses/c1')
  await router.isReady()
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = mount(CourseView, {
    global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
  })
  await flushPromises()
  return wrapper
}

describe('teacher CourseView：已發布活動的「檢視設定」', () => {
  afterEach(() => vi.clearAllMocks())

  it('已發布的活動卡片有眼睛按鈕，連到唯讀設定頁；草稿沒有', async () => {
    const wrapper = await mountAs('teacher')
    const eye = wrapper.find('a[aria-label="檢視設定：已發布活動"]')
    expect(eye.exists()).toBe(true)
    expect(eye.attributes('href')).toBe('/teacher/courses/c1/topics/t-pub/setup')
    expect(wrapper.find('a[aria-label="檢視設定：草稿活動"]').exists()).toBe(false)
  })

  it('助教要有 edit_topics 才看得到眼睛按鈕', async () => {
    const without = await mountAs('ta', ['view_reports'])
    expect(without.find('a[aria-label="檢視設定：已發布活動"]').exists()).toBe(false)
    without.unmount()

    const withEdit = await mountAs('ta', ['edit_topics'])
    expect(withEdit.find('a[aria-label="檢視設定：已發布活動"]').exists()).toBe(true)
  })
})
