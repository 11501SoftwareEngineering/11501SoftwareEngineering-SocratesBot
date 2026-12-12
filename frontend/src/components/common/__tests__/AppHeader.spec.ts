import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import AppHeader from '../AppHeader.vue'
import { useAuthStore, type User } from '@/stores/auth'

const student: User = {
  account_id: 'student-1',
  name: 'Student',
  role: 'STUDENT',
  roles: ['STUDENT'],
  preferred_language: 'zh-TW',
  must_change_password: false,
}

describe('AppHeader Logo', () => {
  let wrapper: VueWrapper | undefined
  let router: Router

  beforeEach(() => {
    setActivePinia(createPinia())
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/', name: 'Home', component: { template: '<div />' } },
        { path: '/login', name: 'Login', component: { template: '<div />' } },
        { path: '/register', name: 'Register', component: { template: '<div />' } },
        { path: '/student/courses', name: 'StudentCourses', component: { template: '<div />' } },
      ],
    })
  })

  afterEach(() => {
    wrapper?.unmount()
    localStorage.clear()
  })

  async function mountHeader() {
    await router.push('/student/courses')
    await router.isReady()
    wrapper = mount(AppHeader, { global: { plugins: [router] } })
    return wrapper
  }

  it('未登入時 Logo 連到公告頁', async () => {
    const header = await mountHeader()
    expect(header.find('a').attributes('href')).toBe('/')
  })

  it('登入後 Logo 仍連到公告頁，而不是自己的首頁，帳號選單照樣顯示', async () => {
    useAuthStore().setAuth('token', student)
    const header = await mountHeader()
    expect(header.find('a').attributes('href')).toBe('/')
    expect(header.find('[aria-haspopup="menu"]').exists()).toBe(true)
  })
})
