import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import AdminLayout from '@/components/admin/AdminLayout.vue'

// 有設定 VITE_GRAFANA_URL 的情況（沒設定時不顯示，見 AdminConsole.spec 的選單測試）
vi.mock('@/lib/grafana', () => ({ grafanaUrl: '/grafana/', isGrafanaRedirect: () => false }))

describe('AdminLayout 的 Grafana 連結', () => {
  it('有設定網址時，選單最後是另開分頁的監控儀表板', async () => {
    const stub = { template: '<div />' }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/admin',
          component: AdminLayout,
          children: [
            { path: 'users', name: 'AdminUsers', component: stub },
            { path: 'users/:userId', name: 'AdminUser', component: stub },
            { path: 'courses', name: 'AdminCourses', component: stub },
            { path: 'courses/:courseId', name: 'AdminCourse', component: stub },
            { path: 'ai', name: 'AdminAi', component: stub },
          ],
        },
      ],
    })
    await router.push('/admin/users')
    const wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
    await flushPromises()

    const link = wrapper.find('[data-testid="admin-grafana-link"]')
    expect(link.attributes()).toMatchObject({ href: '/grafana/', target: '_blank', rel: 'noopener' })
    expect(link.text()).toContain('監控儀表板')
    expect(link.text()).toContain('另開分頁')
    expect(wrapper.findAll('nav a').slice(-1)[0]!.element).toBe(link.element)
    wrapper.unmount()
  })
})
