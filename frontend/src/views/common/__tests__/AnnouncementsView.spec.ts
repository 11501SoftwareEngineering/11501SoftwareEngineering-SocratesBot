import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import AnnouncementsView from '../AnnouncementsView.vue'
import { apiClient } from '@/api/client'
import type { Announcement } from '@/data/announcements'
import { useAuthStore, type User, type UserRole } from '@/stores/auth'

const fixture = vi.hoisted(() => ({ announcements: [] as Announcement[] }))
vi.mock('@/data/announcements', () => fixture)
vi.mock('@/api/client', () => ({
  apiClient: { get: vi.fn<typeof apiClient.get>() },
}))

function userOf(role: UserRole): User {
  return {
    account_id: `${role}-1`,
    name: role,
    role,
    roles: [role],
    preferred_language: 'zh-TW',
    must_change_password: false,
  }
}

describe('AnnouncementsView', () => {
  let wrapper: VueWrapper | undefined

  function mountView() {
    return mount(AnnouncementsView, {
      global: { stubs: { RouterLink: RouterLinkStub } },
    })
  }

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.mocked(apiClient.get).mockReset()
    vi.mocked(apiClient.get).mockRejectedValue(new Error('Backend unavailable'))
    fixture.announcements.splice(0, fixture.announcements.length, {
      id: 'static-1',
      title: '靜態公告標題',
      content: '公告內容',
      published_at: '2026-10-04T18:00:00Z',
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    localStorage.clear()
  })

  it('renders static data and the Taipei date without a query plugin or backend request', () => {
    wrapper = mountView()
    expect(wrapper.find('h1').text()).toBe('公告')
    expect(wrapper.find('article').text()).toContain('靜態公告標題')
    expect(wrapper.find('article').text()).toContain('公告內容')
    expect(wrapper.find('time').text()).toBe('2026-10-05')
    expect(wrapper.find('time').attributes('datetime')).toBe('2026-10-04T18:00:00Z')
    expect(apiClient.get).not.toHaveBeenCalled()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })

  it('shows an empty state without requesting data', () => {
    fixture.announcements.splice(0)
    wrapper = mountView()
    expect(wrapper.find('[role="status"]').text()).toBe('目前沒有公告')
    expect(wrapper.find('article').exists()).toBe(false)
    expect(apiClient.get).not.toHaveBeenCalled()
  })

  it('未登入時不顯示前往首頁的按鈕', () => {
    wrapper = mountView()
    expect(wrapper.findComponent(RouterLinkStub).exists()).toBe(false)
  })

  it.each([
    ['STUDENT', '前往我的課程', 'StudentCourses'],
    ['TEACHER', '前往我的課程', 'TeacherCourses'],
    ['SUPER_ADMIN', '前往老師管理', 'AdminTeachers'],
  ] as const)('%s 登入後顯示「%s」並連到 %s', (role, label, routeName) => {
    useAuthStore().setAuth('token', userOf(role))
    wrapper = mountView()
    const link = wrapper.findComponent(RouterLinkStub)
    expect(link.text()).toBe(label)
    expect(link.props('to')).toEqual({ name: routeName })
  })

  it('學生帳號有助教課程時，按鈕連到助教的首頁（教學端我的課程）', () => {
    const authStore = useAuthStore()
    authStore.setAuth('token', userOf('STUDENT'))
    authStore.hasTaAssignments = true
    wrapper = mountView()
    const link = wrapper.findComponent(RouterLinkStub)
    expect(link.text()).toBe('前往我的課程')
    expect(link.props('to')).toEqual({ name: 'TeacherCourses' })
  })
})
