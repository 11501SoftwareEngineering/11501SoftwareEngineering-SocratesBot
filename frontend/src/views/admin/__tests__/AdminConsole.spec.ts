import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import type { Component } from 'vue'
import AdminLayout from '@/components/admin/AdminLayout.vue'
import { useAdminMenu } from '@/composables/useAdminMenu'
import AiUsageView from '../AiUsageView.vue'
import CourseDetailView from '../CourseDetailView.vue'
import SessionDetailView from '../SessionDetailView.vue'
import CourseManageView from '../CourseManageView.vue'
import UserDetailView from '../UserDetailView.vue'
import UserManageView from '../UserManageView.vue'
import {
  adminConsoleApi,
  type AdminAiEventDetail,
  type AdminAiEventPage,
  type AdminSessionDetail,
  type AdminAiTeacherRow,
  type AdminCourseDetail,
  type AdminUser,
  type AdminUserPage,
} from '@/api/adminConsole'

type Module = typeof import('@/api/adminConsole')
type Api = Module['adminConsoleApi']

vi.mock('@/api/adminConsole', async (importOriginal) => {
  const actual = await importOriginal<Module>()
  return {
    ...actual,
    adminConsoleApi: {
      getAiTeachers: vi.fn<Api['getAiTeachers']>(),
      getAiEvents: vi.fn<Api['getAiEvents']>(),
      getAiEvent: vi.fn<Api['getAiEvent']>(),
      getSession: vi.fn<Api['getSession']>(),
      getUsers: vi.fn<Api['getUsers']>(),
      getUser: vi.fn<Api['getUser']>(),
      renameUser: vi.fn<Api['renameUser']>(),
      resetUserPassword: vi.fn<Api['resetUserPassword']>(),
      getCourses: vi.fn<Api['getCourses']>(),
      getCourse: vi.fn<Api['getCourse']>(),
      createUser: vi.fn<Api['createUser']>(),
      deleteUser: vi.fn<Api['deleteUser']>(),
      deleteCourse: vi.fn<Api['deleteCourse']>(),
      removeCourseMember: vi.fn<Api['removeCourseMember']>(),
    },
  }
})

const student: AdminUser = {
  id: 'u1',
  account_id: 'stu1',
  name: '王小明',
  role: 'USER',
  is_super_admin: false,
  must_change_password: false,
  course_count: 2,
  created_at: '2026-11-01T00:00:00Z',
}
const teacher: AdminUser = {
  ...student,
  id: 't1',
  account_id: 'teach1',
  name: '林老師',
  role: 'TEACHER',
}
const admin: AdminUser = {
  ...student,
  id: 'a1',
  account_id: 'admin',
  name: '管理員',
  is_super_admin: true,
}

function page(items: AdminUser[], total = items.length): AdminUserPage {
  return { items, total, page: 1, page_size: 20, counts: { USER: 120, TEACHER: 5, ADMIN: 2 } }
}

/** 對話框掛在 body 上（teleport），用文字找按鈕 */
function bodyButton(text: string) {
  return Array.from(document.querySelectorAll('button')).find((b) => b.textContent?.trim() === text)
}

describe('管理員主控台', () => {
  let wrapper: VueWrapper | undefined
  let router: Router

  async function mountAt(path: string, component: Component) {
    const stub = { template: '<div />' }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/admin/users', name: 'AdminUsers', component: UserManageView },
        { path: '/admin/users/:userId', name: 'AdminUser', component: UserDetailView },
        { path: '/admin/courses', name: 'AdminCourses', component: CourseManageView },
        { path: '/admin/courses/:courseId', name: 'AdminCourse', component: CourseDetailView },
        { path: '/admin/ai', name: 'AdminAi', component: stub },
        { path: '/admin/sessions/:sessionId', name: 'AdminSession', component: SessionDetailView },
      ],
    })
    await router.push(path)
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(component, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
      attachTo: document.body,
    })
    await flushPromises()
    return wrapper
  }

  afterEach(() => {
    wrapper?.unmount()
    vi.clearAllMocks()
  })

  it('左側選單：進 /admin 預設是帳號管理，詳情頁也標示所屬的選單項目', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    const stub = { template: '<div />' }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/admin',
          component: AdminLayout,
          children: [
            { path: '', redirect: { name: 'AdminUsers' } },
            { path: 'users', name: 'AdminUsers', component: stub },
            { path: 'users/:userId', name: 'AdminUser', component: stub },
            { path: 'courses', name: 'AdminCourses', component: stub },
            { path: 'courses/:courseId', name: 'AdminCourse', component: stub },
            { path: 'ai', name: 'AdminAi', component: stub },
            { path: 'incidents', name: 'AdminIncidents', component: stub },
          ],
        },
      ],
    })
    await router.push('/admin')
    wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('AdminUsers')
    const links = wrapper.findAll('nav a')
    expect(links.map((a) => a.attributes('href'))).toEqual([
      '/admin/users',
      '/admin/courses',
      '/admin/ai',
      '/admin/incidents',
    ])
    expect(wrapper.find('[aria-current="page"]').text()).toBe('帳號管理')

    await router.push('/admin/courses/c1')
    await flushPromises()
    expect(wrapper.find('[aria-current="page"]').text()).toBe('課程管理')
  })

  it('窄螢幕：選單收起來，按頁首的開關從旁邊滑出，換頁後自動關掉', async () => {
    const stub = { template: '<div />' }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/admin',
          component: AdminLayout,
          children: [
            { path: 'users', name: 'AdminUsers', component: stub },
            { path: 'courses', name: 'AdminCourses', component: stub },
            { path: 'ai', name: 'AdminAi', component: stub },
            { path: 'incidents', name: 'AdminIncidents', component: stub },
          ],
        },
      ],
    })
    await router.push('/admin/users')
    wrapper = mount(
      { template: '<RouterView />' },
      { global: { plugins: [router] }, attachTo: document.body },
    )
    await flushPromises()
    expect(document.querySelector('[role="dialog"]')).toBeNull()

    // jsdom 沒有 matchMedia，useMediaQuery 當成窄螢幕；開關按鈕在 AppHeader，這裡直接呼叫共用的 toggle
    useAdminMenu().toggle()
    await flushPromises()
    const dialog = document.querySelector('[role="dialog"]')!
    const links = Array.from(dialog.querySelectorAll('nav a'))
    expect(links.map((a) => a.textContent?.trim())).toEqual([
      '帳號管理',
      '課程管理',
      'AI 用量與事件',
      'AI 事件分析',
    ])

    ;(links[1] as HTMLAnchorElement).click()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('AdminCourses')
    expect(document.querySelector('[role="dialog"]')).toBeNull()
  })

  it('寬螢幕：選單可以收起來再展開', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({
        matches: true,
        addEventListener: vi.fn<() => void>(),
        removeEventListener: vi.fn<() => void>(),
      })),
    )
    const stub = { template: '<div />' }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/admin',
          component: AdminLayout,
          children: [
            { path: 'users', name: 'AdminUsers', component: stub },
            { path: 'courses', name: 'AdminCourses', component: stub },
            { path: 'ai', name: 'AdminAi', component: stub },
            { path: 'incidents', name: 'AdminIncidents', component: stub },
          ],
        },
      ],
    })
    await router.push('/admin/users')
    wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
    await flushPromises()
    const menu = useAdminMenu()
    expect(menu.expanded.value).toBe(true)
    expect(wrapper.find('aside').classes()).toContain('lg:block')

    menu.toggle()
    await flushPromises()
    expect(menu.expanded.value).toBe(false)
    expect(wrapper.find('aside').classes()).not.toContain('lg:block')
    expect(document.querySelector('[role="dialog"]')).toBeNull()

    menu.toggle()
    await flushPromises()
    expect(wrapper.find('aside').classes()).toContain('lg:block')
    vi.unstubAllGlobals()
  })

  it('帳號管理預設是學生分頁，分頁上顯示各自人數，沒有「全部」', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    const w = await mountAt('/admin/users', UserManageView)
    expect(adminConsoleApi.getUsers).toHaveBeenCalledWith({
      role: 'USER',
      q: undefined,
      page: 1,
      page_size: 20,
    })
    const tabs = w.findAll('[aria-pressed]').map((b) => b.text().replace(/\s+/g, ''))
    expect(tabs).toEqual(['學生120', '老師5', '管理員2'])
    // 學生分頁是「新增學生」，學生也可以刪除
    expect(w.text()).not.toContain('新增老師')
    expect(w.text()).toContain('新增學生')
    expect(w.find('button[aria-label="刪除 王小明"]').exists()).toBe(true)
    expect(w.find('a[href="/admin/users/u1"]').exists()).toBe(true)
  })

  it('帳號以表格列出，改名、重設密碼只有文字沒有圖示', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(
      page([
        { ...student, must_change_password: true },
        { ...student, id: 'u2', name: '李小華' },
      ]),
    )
    const w = await mountAt('/admin/users', UserManageView)
    expect(w.findAll('thead th').map((th) => th.text())).toEqual([
      '帳號',
      '姓名',
      '課程數',
      '建立日期',
      '狀態',
      '操作',
    ])
    const cells = w
      .findAll('tbody tr')[0]!
      .findAll('th, td')
      .map((c) => c.text())
    expect(cells.slice(0, 5)).toEqual(['stu1', '王小明', '2', '2026-11-01', '待修改密碼'])
    // 狀態是純文字（不是標籤），待修改密碼只換字色
    expect(w.findAll('tbody tr')[0]!.findAll('td')[3]!.classes()).toContain('text-destructive-dark')
    // 沒有特別狀態的顯示「正常」，不留空
    expect(w.findAll('tbody tr')[1]!.findAll('td')[3]!.text()).toBe('正常')
    const buttons = w.findAll('tbody tr')[0]!.findAll('button')
    expect(buttons.map((b) => b.text())).toEqual(['改名', '重設密碼', '刪除'])
    expect(buttons.every((b) => !b.find('svg, img').exists())).toBe(true)
  })

  it('管理員分頁只列出來：不能點、沒有按鈕', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([admin]))
    const w = await mountAt('/admin/users?role=ADMIN', UserManageView)
    expect(adminConsoleApi.getUsers).toHaveBeenCalledWith(
      expect.objectContaining({ role: 'ADMIN' }),
    )
    expect(w.find('tbody th').text()).toBe('admin')
    expect(w.find('tbody a').exists()).toBe(false)
    expect(w.findAll('tbody button')).toHaveLength(0)
    // 欄位跟學生、老師分頁一樣，切換分頁時寬度不變
    expect(w.findAll('thead th').map((th) => th.text())).toEqual([
      '帳號',
      '姓名',
      '課程數',
      '建立日期',
      '狀態',
      '操作',
    ])
  })

  it('老師分頁可以新增老師，並顯示初始密碼', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([teacher]))
    vi.mocked(adminConsoleApi.createUser).mockResolvedValue({
      account_id: 'teach2',
      name: '陳老師',
      role: 'TEACHER',
      password: 'init-pass-123',
      message: 'User created',
    })
    const w = await mountAt('/admin/users?role=TEACHER', UserManageView)
    await w
      .findAll('button')
      .find((b) => b.text().includes('新增老師'))!
      .trigger('click')
    await flushPromises()
    const inputs = document.querySelectorAll<HTMLInputElement>('[role="dialog"] input')
    inputs[0]!.value = 'teach2'
    inputs[0]!.dispatchEvent(new Event('input'))
    inputs[1]!.value = '陳老師'
    inputs[1]!.dispatchEvent(new Event('input'))
    document.querySelector<HTMLFormElement>('[role="dialog"] form')!.requestSubmit()
    await flushPromises()
    expect(adminConsoleApi.createUser).toHaveBeenCalledWith({
      account_id: 'teach2',
      name: '陳老師',
      role: 'TEACHER',
    })
    expect(document.body.textContent).toContain('init-pass-123')
  })

  it('老師分頁可以刪除老師', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([teacher]))
    vi.mocked(adminConsoleApi.deleteUser).mockResolvedValue()
    const w = await mountAt('/admin/users?role=TEACHER', UserManageView)
    await w.find('button[aria-label="刪除 林老師"]').trigger('click')
    await flushPromises()
    bodyButton('確認')!.click()
    await flushPromises()
    expect(adminConsoleApi.deleteUser).toHaveBeenCalledWith('t1')
  })

  it('改名：帶入原本的姓名，送出去掉前後空白的新姓名', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    vi.mocked(adminConsoleApi.renameUser).mockResolvedValue({ ...student, name: '王大明' })
    const w = await mountAt('/admin/users', UserManageView)
    await w.find('button[aria-label="修改 王小明 的姓名"]').trigger('click')
    await flushPromises()
    const input = document.querySelector<HTMLInputElement>('[role="dialog"] input')!
    expect(input.value).toBe('王小明')
    input.value = '  王大明 '
    input.dispatchEvent(new Event('input'))
    document.querySelector<HTMLFormElement>('[role="dialog"] form')!.requestSubmit()
    await flushPromises()
    expect(adminConsoleApi.renameUser).toHaveBeenCalledWith('u1', '王大明')
  })

  it('重設學生密碼：確認後顯示新的初始密碼，不寫「教師姓名」', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    vi.mocked(adminConsoleApi.resetUserPassword).mockResolvedValue({
      password: 'new-initial-pass',
      message: 'Password reset',
    })
    const w = await mountAt('/admin/users', UserManageView)
    await w.find('button[aria-label="重設 王小明 的密碼"]').trigger('click')
    await flushPromises()
    bodyButton('重設')!.click()
    await flushPromises()
    expect(adminConsoleApi.resetUserPassword).toHaveBeenCalledWith('u1')
    expect(document.body.textContent).toContain('new-initial-pass')
    expect(document.body.textContent).not.toContain('教師姓名')
  })

  it('切換頁碼會更新網址並重新查詢', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student], 45))
    const w = await mountAt('/admin/users', UserManageView)
    expect(w.text()).toContain('第 1 / 3 頁')
    await w
      .findAll('nav button')
      .find((b) => b.text() === '下一頁')!
      .trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.page).toBe('2')
    expect(adminConsoleApi.getUsers).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }))
  })

  it('網址的頁碼不是正整數就當第 1 頁，超過總頁數就改成最後一頁', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student], 45))
    await mountAt('/admin/users?page=2.5', UserManageView)
    expect(adminConsoleApi.getUsers).toHaveBeenCalledWith(expect.objectContaining({ page: 1 }))
    wrapper?.unmount()

    // 例如在第 5 頁刪掉最後一筆：只剩 3 頁，跳回第 3 頁，不會停在沒有分頁按鈕的空頁
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([], 45))
    await mountAt('/admin/users?page=5', UserManageView)
    expect(router.currentRoute.value.query.page).toBe('3')
    expect(adminConsoleApi.getUsers).toHaveBeenLastCalledWith(expect.objectContaining({ page: 3 }))
  })

  it('網址的 ?q= 從外面改變（上一頁）時，搜尋框跟著改，頁碼不會被清掉', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student], 45))
    const w = await mountAt('/admin/users?q=wang', UserManageView)
    const input = w.find('input[type="search"], input')
    expect((input.element as HTMLInputElement).value).toBe('wang')

    await router.replace({ query: { q: 'lin', page: '2' } })
    await flushPromises()
    await new Promise((resolve) => setTimeout(resolve, 350))
    await flushPromises()
    expect((input.element as HTMLInputElement).value).toBe('lin')
    expect(router.currentRoute.value.query).toEqual({ q: 'lin', page: '2' })
  })

  it('課程管理的標題旁顯示課程總數', async () => {
    vi.mocked(adminConsoleApi.getCourses).mockResolvedValue({
      items: [],
      total: 12,
      page: 1,
      page_size: 20,
    })
    const w = await mountAt('/admin/courses', CourseManageView)
    const heading = w.find('h1')
    expect(heading.text()).toBe('課程管理')
    expect(heading.element.parentElement?.textContent).toContain('12')
  })

  it('老師的帳號詳情可以改名、重設密碼、刪除，麵包屑回到老師分頁', async () => {
    vi.mocked(adminConsoleApi.getUser).mockResolvedValue({
      ...teacher,
      courses: [
        {
          course_id: 'c1',
          course_name: '哲學概論',
          course_role: 'TEACHER',
          joined_at: null,
          left_at: null,
        },
      ],
    })
    const w = await mountAt('/admin/users/t1', UserDetailView)
    const buttons = w.findAll('button').map((b) => b.text())
    expect(buttons).toEqual(expect.arrayContaining(['改名', '重設密碼', '刪除']))
    expect(w.text()).toContain('授課老師')
    expect(w.find('a[href="/admin/users?role=TEACHER"]').exists()).toBe(true)
  })

  it('管理員的帳號詳情：麵包屑回到管理員分頁', async () => {
    vi.mocked(adminConsoleApi.getUser).mockResolvedValue({ ...admin, courses: [] })
    const w = await mountAt('/admin/users/a1', UserDetailView)
    expect(w.find('a[href="/admin/users?role=ADMIN"]').exists()).toBe(true)
  })

  it('學生的帳號詳情可以刪除，退出的課程顯示退出日期', async () => {
    vi.mocked(adminConsoleApi.getUser).mockResolvedValue({
      ...student,
      courses: [
        {
          course_id: 'c1',
          course_name: '哲學概論',
          course_role: 'STUDENT',
          joined_at: '2026-11-02T00:00:00Z',
          left_at: '2026-11-20T00:00:00Z',
        },
      ],
    })
    const w = await mountAt('/admin/users/u1', UserDetailView)
    expect(w.findAll('button').map((b) => b.text())).toContain('刪除')
    expect(w.findAll('button').every((b) => !b.find('svg, img').exists())).toBe(true)
    const cells = w
      .findAll('tbody tr')[0]!
      .findAll('th, td')
      .map((c) => c.text())
    expect(cells).toEqual(['哲學概論', '學生', '2026-11-02', '2026-11-20'])
    expect(w.find('a[href="/admin/courses/c1"]').exists()).toBe(true)
  })

  const lin: AdminAiTeacherRow = {
    teacher: { id: 't1', account_id: 'lin', name: '林老師' },
    api_key_configured: true,
    request_count: 1000,
    total_tokens: 50000,
    server_cost_usd: 1.2,
    failed_count: 100,
    failure_rate: 0.1,
    last_used_at: '2026-12-03T02:05:00Z',
  }
  const wang: AdminAiTeacherRow = {
    teacher: { id: 't2', account_id: 'wang', name: '王老師' },
    api_key_configured: true,
    request_count: 3000,
    total_tokens: null,
    server_cost_usd: 0.5,
    failed_count: 0,
    failure_rate: 0,
    last_used_at: '2026-12-02T00:00:00Z',
  }
  const chen: AdminAiTeacherRow = {
    teacher: { id: 't3', account_id: 'chen', name: '陳老師' },
    api_key_configured: false,
    request_count: 0,
    total_tokens: 0,
    server_cost_usd: 0,
    failed_count: 0,
    failure_rate: null,
    last_used_at: null,
  }
  const eventPage: AdminAiEventPage = {
    items: [
      {
        id: 'e1',
        started_at: '2026-12-03T02:05:00Z',
        teacher: lin.teacher,
        course: { id: 'c1', name: '哲學概論' },
        topic: { id: 'tp1', title: '善意的謊言' },
        session_id: 's1',
        has_payload: true,
        stage: 'dialogue',
        task: 'dialogue_status',
        model_id: 'openai/gpt-6-luna',
        credential_source: 'server',
        status: 'failed',
        error_reason: 'http_429',
        http_status: 429,
        latency_ms: 1840,
        total_tokens: null,
        cost_usd: null,
      },
      {
        id: 'e2',
        started_at: '2026-12-03T02:00:00Z',
        teacher: wang.teacher,
        course: { id: 'c2', name: '物理' },
        topic: null,
        session_id: null,
        has_payload: false,
        stage: 'report',
        task: 'personal_report',
        model_id: 'openai/gpt-6-luna',
        credential_source: 'teacher',
        status: 'success',
        error_reason: null,
        http_status: 200,
        latency_ms: 900,
        total_tokens: 777,
        cost_usd: null,
      },
      {
        id: 'e3',
        started_at: '2026-12-03T01:55:00Z',
        teacher: lin.teacher,
        course: { id: 'c1', name: '哲學概論' },
        topic: { id: 'tp1', title: '善意的謊言' },
        session_id: null,
        has_payload: true,
        stage: 'dialogue',
        task: 'dialogue_reply',
        model_id: 'openai/gpt-6-luna',
        credential_source: 'server',
        status: 'success',
        error_reason: null,
        http_status: 200,
        latency_ms: 700,
        total_tokens: 1234,
        cost_usd: 0.0123,
      },
    ],
    total: 41,
    page: 1,
    page_size: 20,
    stats: {
      request_count: 41,
      teacher_tokens: 3000,
      server_tokens: 12000,
      server_cost_usd: 0.25,
      failed_count: 20,
      failure_rate: 0.5,
    },
  }
  const names = (w: VueWrapper) => w.findAll('tbody tr').map((r) => r.find('th').text())

  it('AI 頁分頁一：每位老師一列，成本只算系統 key，沒設定 API 的有提示，預設依系統 key 成本排序', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([chen, wang, lin])
    const w = await mountAt('/admin/ai', AiUsageView)
    expect(adminConsoleApi.getAiTeachers).toHaveBeenCalledWith({})
    expect(names(w)).toEqual(['lin', 'wang', 'chen'])
    const [linRow, , chenRow] = w.findAll('tbody tr')
    expect(linRow!.text()).toContain('US$1.20')
    expect(linRow!.text()).toContain('50,000')
    expect(linRow!.find('[data-testid="own-key"]').text()).toBe('已設定')
    // 老師自有 key 的花費不給管理員看
    expect(w.find('[data-testid="sort-teacher_cost_usd"]').exists()).toBe(false)
    expect(w.text()).not.toContain('自有 key 成本')
    expect(linRow!.text()).toContain('10%')
    expect(linRow!.text()).toContain('2026-12-03 10:05')
    expect(chenRow!.find('[data-testid="own-key"]').text()).toBe('尚未設定 API')
    expect(w.find('a[href="/admin/users/t1"]').exists()).toBe(false)
    expect(
      w
        .find('[data-testid="sort-server_cost_usd"]')
        .element.closest('th')!
        .getAttribute('aria-sort'),
    ).toBe('descending')
    // 點老師帳號：切到事件列表並篩選這位老師
    await w.find('a[aria-label="查看 lin 的 AI 事件"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ tab: 'events', teacher: 't1' })
  })

  it('AI 頁分頁一：點表頭排序，再點一次反過來；沒有資料的永遠排最後', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([chen, wang, lin])
    const w = await mountAt('/admin/ai', AiUsageView)
    await w.find('[data-testid="sort-request_count"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ sort: 'request_count' })
    expect(names(w)).toEqual(['wang', 'lin', 'chen'])
    await w.find('[data-testid="sort-request_count"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ sort: 'request_count', dir: 'asc' })
    expect(names(w)).toEqual(['chen', 'lin', 'wang'])
    // wang 的 tokens 不明：升冪、降冪都排最後
    await w.find('[data-testid="sort-total_tokens"]').trigger('click')
    await flushPromises()
    expect(names(w).slice(-1)[0]).toBe('wang')
    await w.find('[data-testid="sort-total_tokens"]').trigger('click')
    await flushPromises()
    expect(names(w).slice(-1)[0]).toBe('wang')
    // 依有沒有設定自己的 API key 排序：沒設定的在最後
    await w.find('[data-testid="sort-api_key_configured"]').trigger('click')
    await flushPromises()
    expect(names(w).slice(-1)[0]).toBe('chen')
  })

  it('AI 頁分頁一：日期篩選寫進網址並帶給 API', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    const w = await mountAt('/admin/ai', AiUsageView)
    await w.find('[data-testid="date-from"]').setValue('2026-12-01')
    await w.find('[data-testid="date-to"]').setValue('2026-12-04')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ from: '2026-12-01', to: '2026-12-04' })
    expect(adminConsoleApi.getAiTeachers).toHaveBeenLastCalledWith({
      start: '2026-12-01',
      end: '2026-12-04',
    })
    // 點老師帶到事件列表時沿用日期範圍
    expect(w.find('a[aria-label="查看 lin 的 AI 事件"]').attributes('href')).toBe(
      '/admin/ai?tab=events&teacher=t1&from=2026-12-01&to=2026-12-04',
    )
    // 清除日期會同時清掉兩個（同一個 tick 改兩個值也不會互相蓋掉）
    await w.find('button[aria-label="清除日期"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({})
  })

  it('AI 頁：日期範圍顛倒時把另一端改成同一天，不送出錯誤的範圍', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    const w = await mountAt('/admin/ai?from=2026-12-20&to=2026-12-10', AiUsageView)
    expect(router.currentRoute.value.query).toMatchObject({ from: '2026-12-20', to: '2026-12-20' })
    expect(adminConsoleApi.getAiTeachers).toHaveBeenLastCalledWith({
      start: '2026-12-20',
      end: '2026-12-20',
    })
    // 用鍵盤把結束日期改得比開始早：以結束日期為準
    await w.find('[data-testid="date-to"]').setValue('2026-12-05')
    await flushPromises()
    expect(router.currentRoute.value.query).toMatchObject({ from: '2026-12-05', to: '2026-12-05' })
    // 從來沒有送出顛倒的範圍
    const inverted = vi
      .mocked(adminConsoleApi.getAiTeachers)
      .mock.calls.filter(([p]) => p?.start && p.end && p.start > p.end)
    expect(inverted).toEqual([])
  })

  it('AI 頁分頁二：事件列表顯示失敗原因、課程連結和跟著篩選的統計', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin, wang])
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    const w = await mountAt('/admin/ai?tab=events', AiUsageView)
    expect(adminConsoleApi.getAiEvents).toHaveBeenCalledWith({ page: 1, page_size: 20 })
    expect(w.find('[data-testid="stat-requests"]').text()).toBe('41')
    // tokens 依 key 分開；成本只有系統 key
    expect(w.find('[data-testid="stat-teacherTokens"]').text()).toBe('3,000')
    expect(w.find('[data-testid="stat-serverTokens"]').text()).toBe('12,000')
    expect(w.find('[data-testid="stat-tokens"]').exists()).toBe(false)
    expect(w.find('[data-testid="stat-serverCost"]').text()).toBe('US$0.25')
    expect(w.find('[data-testid="stat-teacherCost"]').exists()).toBe(false)
    // 老師自有 key 的呼叫：tokens 照常顯示，成本格留白；不顯示用的是哪一種 key
    expect(w.find('[data-testid="cost-e2"]').text()).toBe('')
    expect(w.find('[data-testid="cost-e3"]').text()).toBe('US$0.0123')
    expect(w.find('thead').text()).not.toContain('Key')
    expect(w.findAll('tbody tr')[1]!.text()).toContain('777')
    expect(w.findAll('tbody tr')[2]!.text()).toContain('1,234')
    expect(w.find('[data-testid="stat-failureRate"]').text()).toBe('50%')
    expect(w.find('[data-testid="reason-e1"]').text()).toBe('HTTP 429')
    expect(w.find('tbody tr').text()).toContain('2026-12-03 10:05')
    expect(w.find('tbody tr').text()).toContain('1.8 s')
    // 老師顯示帳號；老師和課程只顯示文字，不連到帳號或課程管理
    expect(w.find('tbody tr').findAll('td')[1]!.text()).toBe(eventPage.items[0]!.teacher.account_id)
    expect(w.find('tbody a[href^="/admin/users"]').exists()).toBe(false)
    expect(w.find('tbody a[href^="/admin/courses"]').exists()).toBe(false)
    // 對話／活動：活動名稱篩選這個活動，學生端的呼叫可以查看對話
    const scope = w.find('[data-testid="scope-e1"]')
    expect(scope.find('a[href="/admin/ai?tab=events&topic=tp1"]').text()).toBe('善意的謊言')
    expect(scope.find('a[href="/admin/sessions/s1"]').text()).toBe('查看對話')
    expect(w.find('[data-testid="scope-e2"]').text()).toBe('—')
    expect(w.find('[data-testid="scope-e3"]').find('a[href^="/admin/sessions"]').exists()).toBe(
      false,
    )
  })

  it('AI 頁分頁二：篩選帶給 API；只看失敗時失敗率顯示「—」；換條件回第 1 頁', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    vi.mocked(adminConsoleApi.getUser).mockResolvedValue({
      ...teacher,
      courses: [
        {
          course_id: 'c1',
          course_name: '物理',
          course_role: 'TEACHER',
          joined_at: null,
          left_at: null,
        },
      ],
    })
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    const w = await mountAt(
      '/admin/ai?tab=events&status=failed&stage=report&teacher=t1&course=c1&page=2',
      AiUsageView,
    )
    // 課程選單是這位老師授課的課
    expect(adminConsoleApi.getUser).toHaveBeenCalledWith('t1')
    expect(adminConsoleApi.getAiEvents).toHaveBeenCalledWith({
      teacher_id: 't1',
      course_id: 'c1',
      status: 'failed',
      stage: 'report',
      page: 2,
      page_size: 20,
    })
    expect(w.find('[data-testid="stat-failureRate"]').text()).toBe('—')
    await w.find('[data-testid="date-from"]').setValue('2026-12-01')
    await flushPromises()
    expect(router.currentRoute.value.query.page).toBeUndefined()
    expect(adminConsoleApi.getAiEvents).toHaveBeenLastCalledWith(
      expect.objectContaining({ start: '2026-12-01', page: 1 }),
    )
  })

  it('AI 頁分頁二：沒選老師時課程選單停用，網址上的 course 不帶給 API', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    const w = await mountAt('/admin/ai?tab=events&course=c1', AiUsageView)
    expect(adminConsoleApi.getUser).not.toHaveBeenCalled()
    expect(adminConsoleApi.getAiEvents).toHaveBeenCalledWith({ page: 1, page_size: 20 })
    const courseSelect = w.findAll('button[role="combobox"]')[1]!
    expect(courseSelect.attributes('data-disabled')).toBeDefined()
  })

  it('所有管理頁面的標題字級都一樣', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([])
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    vi.mocked(adminConsoleApi.getUser).mockResolvedValue({ ...student, courses: [] })
    const classes: string[] = []
    for (const [path, view] of [
      ['/admin/ai', AiUsageView],
      ['/admin/users', UserManageView],
      ['/admin/users/u1', UserDetailView],
    ] as const) {
      const w = await mountAt(path, view)
      classes.push(
        w
          .find('h1')
          .classes()
          .find((c) => c.startsWith('text-h')) ?? '',
      )
      w.unmount()
      wrapper = undefined
    }
    expect(new Set(classes)).toEqual(new Set(['text-h1-title']))
  })

  it('學生分頁可以新增學生，並顯示初始密碼（姓名欄是「學生姓名」）', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    vi.mocked(adminConsoleApi.createUser).mockResolvedValue({
      account_id: 'stu9',
      name: '李小華',
      role: 'USER',
      password: 'student-pass-9',
      message: 'User created',
    })
    const w = await mountAt('/admin/users', UserManageView)
    await w
      .findAll('button')
      .find((b) => b.text().includes('新增學生'))!
      .trigger('click')
    await flushPromises()
    expect(document.querySelector('[role="dialog"]')!.textContent).toContain('建立學生帳號')
    const inputs = document.querySelectorAll<HTMLInputElement>('[role="dialog"] input')
    inputs[0]!.value = 'stu9'
    inputs[0]!.dispatchEvent(new Event('input'))
    inputs[1]!.value = '李小華'
    inputs[1]!.dispatchEvent(new Event('input'))
    document.querySelector<HTMLFormElement>('[role="dialog"] form')!.requestSubmit()
    await flushPromises()
    expect(adminConsoleApi.createUser).toHaveBeenCalledWith({
      account_id: 'stu9',
      name: '李小華',
      role: 'USER',
    })
    expect(document.body.textContent).toContain('student-pass-9')
    expect(document.body.textContent).toContain('學生姓名')
    expect(document.body.textContent).not.toContain('教師姓名')
  })

  it('刪除學生：確認文字說明對話與報告會一起刪除', async () => {
    vi.mocked(adminConsoleApi.getUsers).mockResolvedValue(page([student]))
    vi.mocked(adminConsoleApi.deleteUser).mockResolvedValue()
    const w = await mountAt('/admin/users', UserManageView)
    await w.find('button[aria-label="刪除 王小明"]').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('他的對話與報告也會一併刪除')
    bodyButton('確認')!.click()
    await flushPromises()
    expect(adminConsoleApi.deleteUser).toHaveBeenCalledWith('u1')
  })

  it('課程管理可以刪除課程', async () => {
    vi.mocked(adminConsoleApi.getCourses).mockResolvedValue({
      items: [
        {
          id: 'c1',
          name: '哲學概論',
          creator: { id: 't1', account_id: 'teach1', name: '林老師' },
          instructors: [],
          student_count: 3,
          topic_count: 1,
          created_at: '2026-11-01T00:00:00Z',
        },
      ],
      total: 1,
      page: 1,
      page_size: 20,
    })
    vi.mocked(adminConsoleApi.deleteCourse).mockResolvedValue()
    const w = await mountAt('/admin/courses', CourseManageView)
    await w.find('button[aria-label="刪除課程 哲學概論"]').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('確認刪除課程?')
    bodyButton('確認')!.click()
    await flushPromises()
    expect(adminConsoleApi.deleteCourse).toHaveBeenCalledWith('c1')
  })

  it('課程詳情：成員可以退出，沒有退出日期欄；刪除課程後回到列表', async () => {
    vi.mocked(adminConsoleApi.getCourse).mockResolvedValue({
      id: 'c1',
      name: '哲學概論',
      description: null,
      invitation_code: 'ABC1234',
      creator: { id: 't1', account_id: 'teach1', name: '林老師' },
      instructors: [{ id: 't1', account_id: 'teach1', name: '林老師' }],
      student_count: 1,
      topic_count: 0,
      created_at: '2026-11-01T00:00:00Z',
      members: [
        {
          user: { id: 'u1', account_id: 'stu1', name: '王小明' },
          role: 'STUDENT',
          joined_at: '2026-11-02T00:00:00Z',
        },
        {
          user: { id: 'u2', account_id: 'stu2', name: '李小華' },
          role: 'TA',
          joined_at: '2026-11-02T00:00:00Z',
        },
      ],
      topics: [],
    })
    vi.mocked(adminConsoleApi.removeCourseMember).mockResolvedValue()
    vi.mocked(adminConsoleApi.deleteCourse).mockResolvedValue()
    const w = await mountAt('/admin/courses/c1', CourseDetailView)
    expect(w.find('button[aria-label="將 王小明 退出課程"]').exists()).toBe(true)
    const memberTable = w.findAll('table').slice(-1)[0]!
    expect(memberTable.findAll('thead th').map((th) => th.text())).toEqual([
      '姓名',
      '帳號',
      '身分',
      '加入日期',
      '操作',
    ])

    // 助教的確認文字說明權限和對話會被刪除
    await w.find('button[aria-label="將 李小華 退出課程"]').trigger('click')
    await flushPromises()
    expect(document.body.textContent).toContain('助教權限和在這門課的對話會被刪除')
    Array.from(document.querySelectorAll('[role="dialog"] button'))
      .find((b) => b.textContent?.trim() === '退出')!
      .dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()
    expect(adminConsoleApi.removeCourseMember).toHaveBeenCalledWith('c1', 'u2')

    await w
      .findAll('button')
      .find((b) => b.text() === '刪除課程')!
      .trigger('click')
    await flushPromises()
    bodyButton('確認')!.click()
    await flushPromises()
    expect(adminConsoleApi.deleteCourse).toHaveBeenCalledWith('c1')
    expect(router.currentRoute.value.name).toBe('AdminCourses')
  })

  it('課程詳情顯示活動階段、對話數與成員', async () => {
    const course: AdminCourseDetail = {
      id: 'c1',
      name: '哲學概論',
      description: '從日常問題出發',
      invitation_code: 'ABC1234',
      creator: { id: 't1', account_id: 'teach1', name: '林老師' },
      instructors: [{ id: 't1', account_id: 'teach1', name: '林老師' }],
      student_count: 1,
      topic_count: 1,
      created_at: '2026-11-01T00:00:00Z',
      members: [
        {
          user: { id: 'u1', account_id: 'stu1', name: '王小明' },
          role: 'STUDENT',
          joined_at: '2026-11-02T00:00:00Z',
        },
      ],
      topics: [
        {
          id: 'tp1',
          title: '說謊一定是錯的嗎',
          stage: 'conversation',
          session_count: 3,
          created_at: '2026-11-05T00:00:00Z',
        },
      ],
    }
    vi.mocked(adminConsoleApi.getCourse).mockResolvedValue(course)
    const w = await mountAt('/admin/courses/c1', CourseDetailView)
    expect(w.text()).toContain('課程代碼：ABC1234')
    expect(w.text()).toContain('林老師（teach1）')
    const [topics, members] = w.findAll('table')
    const topicCells = topics!.findAll('tbody th, tbody td').map((c) => c.text())
    expect(topicCells).toEqual(['說謊一定是錯的嗎', '對話中', '3', '2026-11-05'])
    const memberCells = members!.findAll('tbody th, tbody td').map((c) => c.text())
    expect(memberCells).toEqual(['王小明', 'stu1', '學生', '2026-11-02', '退出'])
    expect(w.find('a[href="/admin/users/u1"]').exists()).toBe(true)
  })

  const eventDetail: AdminAiEventDetail = {
    ...eventPage.items[0]!,
    status: 'success',
    error_reason: null,
    http_status: 200,
    request_json: {
      model: 'openai/gpt-6-luna',
      max_tokens: 1200,
      messages: [
        { role: 'system', content: '你是蘇格拉底式的提問者' },
        { role: 'user', content: [{ type: 'text', text: '我覺得可以說謊' }] },
      ],
    },
    response_text: JSON.stringify({
      id: 'gen-1',
      choices: [{ message: { content: '為什麼？' } }],
    }),
    response_truncated: false,
    payload_expired: false,
    retention_days: 30,
  }

  it('AI 頁分頁二：網址上的活動、對話篩選帶給 API，顯示成可以清除的標籤', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    const w = await mountAt('/admin/ai?tab=events&topic=tp1&session=s1', AiUsageView)
    expect(adminConsoleApi.getAiEvents).toHaveBeenCalledWith({
      topic_id: 'tp1',
      session_id: 's1',
      page: 1,
      page_size: 20,
    })
    expect(w.find('[data-testid="scope-topic"]').text()).toBe('活動：善意的謊言')
    expect(w.find('[data-testid="scope-session"]').text()).toBe('這段對話')
    await w.find('button[aria-label="清除「這段對話」篩選"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query).toEqual({ tab: 'events', topic: 'tp1' })
    expect(w.find('[data-testid="scope-session"]').exists()).toBe(false)
  })

  it('AI 頁分頁二：詳細顯示送給 AI 的內容和回應，可以連到對話', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    vi.mocked(adminConsoleApi.getAiEvent).mockResolvedValue(eventDetail)
    const w = await mountAt('/admin/ai?tab=events', AiUsageView)
    await w.find('[data-testid="detail-e1"]').trigger('click')
    await flushPromises()
    expect(adminConsoleApi.getAiEvent).toHaveBeenCalledWith('e1')
    const dialog = document.querySelector('[role="dialog"]')!
    expect(dialog.textContent).toContain('AI 呼叫詳細')
    const messages = Array.from(dialog.querySelectorAll('[data-testid="request-message"]'))
    expect(
      messages.map((m) => [
        m.querySelector('span')!.textContent,
        m.querySelector('pre')!.textContent,
      ]),
    ).toEqual([
      ['系統指示', '你是蘇格拉底式的提問者'],
      ['輸入', '我覺得可以說謊'],
    ])
    expect(dialog.querySelector('[data-testid="response-reply"]')!.textContent).toBe('為什麼？')
    expect(dialog.querySelector('[data-testid="fact-topic"]')!.textContent?.trim()).toBe(
      '善意的謊言',
    )
    expect(
      dialog.querySelector('[data-testid="detail-conversation-link"]')!.getAttribute('href'),
    ).toBe('/admin/sessions/s1')
  })

  it('AI 頁分頁二：詳細裡老師自有 key 只顯示 tokens、不顯示花費；原始內容過期時顯示提示', async () => {
    vi.mocked(adminConsoleApi.getAiTeachers).mockResolvedValue([lin])
    vi.mocked(adminConsoleApi.getAiEvents).mockResolvedValue(eventPage)
    vi.mocked(adminConsoleApi.getAiEvent).mockResolvedValue({
      ...eventDetail,
      ...eventPage.items[1]!,
      request_json: null,
      response_text: null,
      payload_expired: true,
      retention_days: 30,
    })
    const w = await mountAt('/admin/ai?tab=events', AiUsageView)
    await w.find('[data-testid="detail-e2"]').trigger('click')
    await flushPromises()
    const dialog = document.querySelector('[role="dialog"]')!
    expect(dialog.querySelector('[data-testid="fact-tokens"]')!.textContent?.trim()).toBe('777')
    expect(dialog.querySelector('[data-testid="fact-cost"]')!.textContent?.trim()).toBe(
      '老師自有 key 的花費只有老師本人看得到',
    )
    expect(dialog.querySelector('[data-testid="payload-expired"]')!.textContent?.trim()).toBe(
      '原始內容只保留 30 天，已經刪除',
    )
    expect(dialog.querySelector('[data-testid="detail-conversation-link"]')).toBeNull()
  })

  const sessionDetail: AdminSessionDetail = {
    id: 's1',
    student: { id: 'u1', account_id: 'stu1', name: '王小明' },
    course: { id: 'c1', name: '哲學概論' },
    topic: { id: 'tp1', title: '善意的謊言' },
    status: 'COMPLETED',
    outcome: 'completed',
    goal_reached: true,
    ending_reason: 'goal_reached',
    started_at: '2026-12-03T02:00:00Z',
    completed_at: '2026-12-03T02:30:00Z',
    ended_at: '2026-12-03T02:30:00Z',
    messages: [
      { id: 'm1', sender: 'ai', content: '你覺得呢？', created_at: '2026-12-03T02:00:00Z' },
      { id: 'm2', sender: 'student', content: '可以說謊', created_at: '2026-12-03T02:01:00Z' },
    ],
    lookups: [
      {
        id: 'l1',
        sender: 'student',
        content: '什麼是善意？',
        quote: '你覺得呢？',
        created_at: '2026-12-03T02:02:00Z',
      },
    ],
    ai_events: [eventPage.items[0]!],
  }

  it('對話紀錄頁：顯示完整對話、查詢小幫手和這段對話的 AI 呼叫', async () => {
    vi.mocked(adminConsoleApi.getSession).mockResolvedValue(sessionDetail)
    vi.mocked(adminConsoleApi.getAiEvent).mockResolvedValue(eventDetail)
    const w = await mountAt('/admin/sessions/s1', SessionDetailView)
    expect(adminConsoleApi.getSession).toHaveBeenCalledWith('s1')
    expect(w.find('h1').text()).toBe('善意的謊言')
    expect(w.find('[data-testid="session-student"]').text()).toBe('stu1（王小明）')
    expect(w.findAll('[data-testid="session-message"]').map((m) => m.find('p').text())).toEqual([
      '你覺得呢？',
      '可以說謊',
    ])
    expect(w.find('[data-testid="session-lookup"]').text()).toContain('引用：你覺得呢？')
    expect(w.findAll('[data-testid="session-ai-event"]')).toHaveLength(1)
    // 麵包屑回到 AI 事件列表
    expect(w.find('a[href="/admin/ai?tab=events"]').exists()).toBe(true)
    // 在對話頁打開詳細時，不再顯示「查看對話」
    await w.find('[data-testid="detail-e1"]').trigger('click')
    await flushPromises()
    expect(document.querySelector('[role="dialog"]')!.textContent).toContain('送給 AI 的內容')
    expect(document.querySelector('[data-testid="detail-conversation-link"]')).toBeNull()
  })
})
