import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AdminLayout from '@/components/admin/AdminLayout.vue'

// 有設定 VITE_GRAFANA_URL 的情況（沒設定時不顯示，見 AdminConsole.spec 的選單測試）
vi.mock('@/lib/grafana', () => ({ grafanaUrl: '/grafana/' }))

describe('AdminLayout 的 Grafana 連結', () => {
  it('有設定網址時，選單最後是另開分頁的監控儀表板', async () => {
    // 選單只連到這四頁，其他子頁面用不到
    const pages = {
      users: 'AdminUsers',
      courses: 'AdminCourses',
      ai: 'AdminAi',
      incidents: 'AdminIncidents',
    }
    const children = Object.entries(pages).map(([path, name]) => ({
      path,
      name,
      component: { template: '<div />' },
    }))
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/admin', component: AdminLayout, children }],
    })
    await router.push('/admin/users')
    const wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
    await flushPromises()

    const link = wrapper.find('[data-testid="admin-grafana-link"]')
    expect(link.attributes()).toMatchObject({
      href: '/grafana/',
      target: '_blank',
      rel: 'noopener',
    })
    expect(link.text()).toContain('監控儀表板')
    expect(link.text()).toContain('另開分頁')
    expect(wrapper.findAll('nav a').slice(-1)[0]!.element).toBe(link.element)
    wrapper.unmount()
  })
})
