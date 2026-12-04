import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import CourseView from '../CourseView.vue'
import { coursesApi, type CourseMember } from '@/api/courses'

type Api = (typeof import('@/api/courses'))['coursesApi']

vi.mock('@/api/courses', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/courses')>()
  return {
    ...actual,
    coursesApi: {
      get: vi.fn<Api['get']>(),
      topics: vi.fn<Api['topics']>(),
      members: vi.fn<Api['members']>(),
      blacklist: vi.fn<Api['blacklist']>(),
      removeStudent: vi.fn<Api['removeStudent']>(),
      block: vi.fn<Api['block']>(),
      addStudent: vi.fn<Api['addStudent']>(),
      addTa: vi.fn<Api['addTa']>(),
    },
  }
})

const student: CourseMember = {
  user_id: 'u1',
  account_id: 's001',
  name: '王小明',
  role: 'student',
  joined_at: '2026-09-09T00:00:00Z',
  permissions: [],
}

/** 對話框是 teleport 到 body 的，要從 document 找 */
function dialog() {
  return document.body.querySelector<HTMLElement>('[role="dialog"]')
}
function dialogButton(text: string) {
  return [...(dialog()?.querySelectorAll('button') ?? [])].find(
    (b) => b.textContent?.trim() === text,
  )
}

describe('teacher CourseView：課程成員、黑名單（#306）', () => {
  let wrapper: VueWrapper | undefined

  beforeEach(async () => {
    vi.mocked(coursesApi.get).mockResolvedValue({
      course_id: 'c1',
      name: '哲學概論',
      description: '',
      teacher_name: '王老師',
      my_role: 'teacher',
      my_permissions: [],
      invite_code: 'PHSP3456',
    })
    vi.mocked(coursesApi.topics).mockResolvedValue({
      course_id: 'c1',
      name: '哲學概論',
      invite_code: 'PHSP3456',
      my_role: 'teacher',
      my_permissions: [],
      topics: [],
    })
    vi.mocked(coursesApi.members).mockImplementation(async (_c, role) =>
      role === 'student' ? [student] : [],
    )
    vi.mocked(coursesApi.blacklist).mockResolvedValue([
      { user_id: 'u13', account_id: 's013', name: '謝宜蓁', blocked_at: '2026-09-13T01:00:00Z' },
    ])
    vi.mocked(coursesApi.removeStudent).mockResolvedValue({} as never)
    vi.mocked(coursesApi.block).mockResolvedValue({} as never)
    vi.mocked(coursesApi.addStudent).mockImplementation(async (_c, account_id) => ({
      user_id: 'u13',
      account_id,
      name: '謝宜蓁',
      was_blacklisted: true,
      message: 'ok',
    }))

    const stub = { template: '<div />' }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/teacher/courses', name: 'TeacherCourses', component: stub },
        { path: '/teacher/courses/:courseId', name: 'TeacherCourse', component: CourseView },
        { path: '/teacher/new/:courseId', name: 'TeacherNewActivity', component: stub },
      ],
    })
    await router.push('/teacher/courses/c1')
    await router.isReady()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(CourseView, {
      attachTo: document.body,
      global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
    })
    await flushPromises()
  })

  afterEach(() => {
    wrapper?.unmount()
    document.body.innerHTML = ''
    vi.clearAllMocks()
  })

  it('黑名單平常收起來，展開後列出被封鎖的學生和日期', async () => {
    const toggle = wrapper!.find('button[aria-controls="course-blacklist"]')
    expect(toggle.text()).toContain('黑名單（1）')
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper!.find('#course-blacklist').isVisible()).toBe(false)
    await toggle.trigger('click')
    expect(toggle.attributes('aria-expanded')).toBe('true')
    const list = wrapper!.find('#course-blacklist')
    expect(list.isVisible()).toBe(true)
    expect(list.text()).toContain('謝宜蓁')
    expect(list.text()).toContain('2026-09-13')
  })

  it('「加回課程」：確認後用帳號新增學生（同時解除黑名單）', async () => {
    await wrapper!.find('button[aria-controls="course-blacklist"]').trigger('click')
    await wrapper!.find('button[aria-label="把 謝宜蓁 加回課程"]').trigger('click')
    await flushPromises()
    expect(dialog()?.textContent).toContain('會解除「謝宜蓁」的黑名單')
    dialogButton('加回課程')!.click()
    await flushPromises()
    expect(coursesApi.addStudent).toHaveBeenCalledWith('c1', 's013')
  })

  it('移除學生：沒勾黑名單只移除；勾了改呼叫加入黑名單', async () => {
    const remove = () => wrapper!.find('button[aria-label="移除學生 王小明"]').trigger('click')
    await remove()
    await flushPromises()
    dialogButton('移除')!.click()
    await flushPromises()
    expect(coursesApi.removeStudent).toHaveBeenCalledWith('c1', 'u1')
    expect(coursesApi.block).not.toHaveBeenCalled()

    await remove()
    await flushPromises()
    const checkbox = dialog()!.querySelector<HTMLInputElement>('input[type="checkbox"]')!
    expect(checkbox.checked).toBe(false)
    checkbox.click()
    await flushPromises()
    dialogButton('移除')!.click()
    await flushPromises()
    expect(coursesApi.block).toHaveBeenCalledWith('c1', 'u1')
    expect(coursesApi.removeStudent).toHaveBeenCalledTimes(1)
  })

  it('新增學生：先檢查，在黑名單的帳號會提醒「同時解除黑名單」，確認後才送出', async () => {
    await wrapper!.find('input[placeholder="輸入帳號"]').setValue(' s013 ')
    await wrapper!.findAll('form')[0]!.trigger('submit')
    await flushPromises()
    expect(coursesApi.addStudent).toHaveBeenCalledWith('c1', 's013', { check: true })
    expect(dialog()?.textContent).toContain('姓名：謝宜蓁')
    expect(dialog()?.textContent).toContain('新增後會同時解除黑名單')
    dialogButton('新增')!.click()
    await flushPromises()
    expect(coursesApi.addStudent).toHaveBeenLastCalledWith('c1', 's013')
    expect(dialog()).toBeNull()
  })

  it('沒填帳號就按新增：提示、不呼叫 API', async () => {
    await wrapper!.findAll('form')[0]!.trigger('submit')
    expect(wrapper!.find('[role="alert"]').text()).toBe('請輸入帳號')
    expect(coursesApi.addStudent).not.toHaveBeenCalled()
  })
})
