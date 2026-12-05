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
      unblock: vi.fn<Api['unblock']>(),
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

async function mountAs(role: 'teacher' | 'ta') {
  const permissions = role === 'ta' ? (['view_members'] as const) : ([] as const)
  vi.mocked(coursesApi.get).mockResolvedValue({
    course_id: 'c1',
    name: '哲學概論',
    description: '',
    teacher_name: '王老師',
    my_role: role,
    my_permissions: [...permissions],
    invite_code: 'PHSP3456',
  })
  vi.mocked(coursesApi.topics).mockResolvedValue({
    course_id: 'c1',
    name: '哲學概論',
    invite_code: 'PHSP3456',
    my_role: role,
    my_permissions: [...permissions],
    topics: [],
  })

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
  const wrapper = mount(CourseView, {
    attachTo: document.body,
    global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
  })
  await flushPromises()
  return wrapper
}

function tab(wrapper: VueWrapper, label: string) {
  return wrapper
    .find('section[aria-label="成員管理"]')
    .findAll('button')
    .find((b) => b.text().startsWith(label))!
}

describe('teacher CourseView：成員管理、黑名單（#306）', () => {
  let wrapper: VueWrapper | undefined

  beforeEach(() => {
    vi.mocked(coursesApi.members).mockImplementation(async (_c, role) =>
      role === 'student' ? [student] : [],
    )
    vi.mocked(coursesApi.blacklist).mockResolvedValue([
      {
        course_id: 'c1',
        course_name: '哲學概論',
        user_id: 'u13',
        account_id: 's013',
        name: '謝宜蓁',
        blocked_at: '2026-09-13T01:00:00Z',
        blocked_by: 'u-wang',
      },
    ])
    vi.mocked(coursesApi.removeStudent).mockResolvedValue({} as never)
    vi.mocked(coursesApi.block).mockResolvedValue({} as never)
    vi.mocked(coursesApi.unblock).mockResolvedValue({} as never)
  })

  afterEach(() => {
    wrapper?.unmount()
    document.body.innerHTML = ''
    vi.clearAllMocks()
  })

  it('老師：成員管理有學生名單（人數）、助教管理、黑名單三個分頁', async () => {
    wrapper = await mountAs('teacher')
    const section = wrapper.find('section[aria-label="成員管理"]')
    expect(section.find('h2').text()).toBe('成員管理')
    expect(tab(wrapper, '學生名單').text()).toContain('1')
    expect(tab(wrapper, '助教管理')).toBeTruthy()
    expect(tab(wrapper, '黑名單')).toBeTruthy()
    expect(coursesApi.blacklist).toHaveBeenCalledWith('c1')
  })

  it('助教：只有學生名單，看不到黑名單、也不會查黑名單', async () => {
    wrapper = await mountAs('ta')
    const labels = wrapper
      .find('section[aria-label="成員管理"]')
      .findAll('button')
      .map((b) => b.text())
    expect(labels.some((l) => l.startsWith('學生名單'))).toBe(true)
    expect(labels.some((l) => l.startsWith('黑名單'))).toBe(false)
    expect(coursesApi.blacklist).not.toHaveBeenCalled()
  })

  it('黑名單分頁：列出姓名、帳號；解除前確認（照 Figma），確認後呼叫解除黑名單', async () => {
    wrapper = await mountAs('teacher')
    await tab(wrapper, '黑名單').trigger('click')
    const section = wrapper.find('section[aria-label="成員管理"]')
    expect(section.text()).toContain('謝宜蓁')
    expect(section.text()).toContain('s013')
    expect(section.text()).not.toContain('王小明')

    await wrapper.find('button[aria-label="解除 謝宜蓁 的黑名單"]').trigger('click')
    await flushPromises()
    expect(dialog()?.textContent).toContain('確定要解除黑名單？')
    expect(dialog()?.textContent).toContain('學生將可再次透過課程代碼加入課程')
    expect(dialog()?.textContent).toContain('帳號：s013')
    expect(dialog()?.textContent).toContain('姓名：謝宜蓁')
    dialogButton('解除')!.click()
    await flushPromises()
    expect(coursesApi.unblock).toHaveBeenCalledWith('c1', 'u13')
    expect(dialog()).toBeNull()
  })

  it('黑名單是空的：顯示提示', async () => {
    vi.mocked(coursesApi.blacklist).mockResolvedValue([])
    wrapper = await mountAs('teacher')
    await tab(wrapper, '黑名單').trigger('click')
    expect(wrapper.find('section[aria-label="成員管理"]').text()).toContain('黑名單是空的')
  })

  it('移除學生：沒勾黑名單只移除；勾了改呼叫加入黑名單；每次打開都是沒勾的', async () => {
    wrapper = await mountAs('teacher')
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

    await remove()
    await flushPromises()
    expect(dialog()!.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(false)
  })
})
