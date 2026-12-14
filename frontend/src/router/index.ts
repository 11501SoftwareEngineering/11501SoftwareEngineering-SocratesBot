import {
  createRouter,
  createWebHistory,
  type RouteMeta,
  type RouteRecordRaw,
  type RouteRecordSingleView,
} from 'vue-router'
import type { UserRole } from '@/api/auth'
import { translate } from '@/i18n'
import { useAuthStore } from '@/stores/auth'

declare module 'vue-router' {
  interface RouteMeta {
    requiresAuth?: boolean
    roles?: UserRole[]
    /** 已登入的人不需要看到的頁面（登入、註冊），會直接導回他的首頁 */
    guestOnly?: boolean
    /** 教學端頁面：老師，或在某門課當助教的學生才能進 */
    teaching?: boolean
    /** 瀏覽器分頁標題 */
    /** 分頁標題的 i18n key（routes.*） */
    title?: string
  }
}

type PageComponent = RouteRecordSingleView['component']

/** 一個頁面：網址、路由名稱、瀏覽器分頁標題（i18n 的 routes.* key）、頁面元件（延遲載入） */
function page(
  path: string,
  name: string,
  title: string,
  component: PageComponent,
  meta: RouteMeta = {},
): RouteRecordRaw {
  return { path, name, component, meta: { ...meta, title } }
}

/**
 * 某個身分的一組頁面：需要登入、只有 roles 能進；打開前綴網址時導到第一個頁面。
 * layout：這組頁面共用的外框元件（裡面放 <RouterView />），例如管理員的左側選單
 */
function section(
  path: string,
  roles: UserRole[],
  children: RouteRecordRaw[],
  meta: RouteMeta = {},
  layout?: PageComponent,
): RouteRecordRaw {
  const home = children[0]?.name
  const record = {
    path,
    meta: { requiresAuth: true, roles, ...meta },
    children: [{ path: '', redirect: { name: home } }, ...children],
  }
  return layout ? { ...record, component: layout } : record
}

const routes: RouteRecordRaw[] = [
  // 公開頁面
  {
    ...page('/', 'Home', 'home', () => import('@/views/common/AnnouncementsView.vue')),
    alias: '/announcements',
  },
  page('/login', 'Login', 'login', () => import('@/views/auth/LoginView.vue'), { guestOnly: true }),
  page('/register', 'Register', 'register', () => import('@/views/auth/RegisterView.vue'), {
    guestOnly: true,
  }),

  // 管理員：左側選單的共用版型（AdminLayout），進 /admin 預設是第一個頁面「帳號管理」
  section(
    '/admin',
    ['SUPER_ADMIN'],
    [
      page('users', 'AdminUsers', 'adminUsers', () => import('@/views/admin/UserManageView.vue')),
      page(
        'users/:userId',
        'AdminUser',
        'adminUser',
        () => import('@/views/admin/UserDetailView.vue'),
      ),
      page(
        'courses',
        'AdminCourses',
        'adminCourses',
        () => import('@/views/admin/CourseManageView.vue'),
      ),
      page(
        'courses/:courseId',
        'AdminCourse',
        'adminCourse',
        () => import('@/views/admin/CourseDetailView.vue'),
      ),
      page('ai', 'AdminAi', 'adminAi', () => import('@/views/admin/AiUsageView.vue')),
      page(
        'incidents',
        'AdminIncidents',
        'adminIncidents',
        () => import('@/views/admin/IncidentAnalysisView.vue'),
      ),
      page(
        'sessions/:sessionId',
        'AdminSession',
        'adminSession',
        () => import('@/views/admin/SessionDetailView.vue'),
      ),
      // 舊網址：老師管理已併入帳號管理的「老師」分頁；總覽頁改成左側選單
      { path: 'teachers', redirect: { name: 'AdminUsers', query: { role: 'TEACHER' } } },
      { path: 'overview', redirect: { name: 'AdminUsers' } },
    ],
    {},
    () => import('@/components/admin/AdminLayout.vue'),
  ),

  // 教學端（路徑照 Prototype）：老師與助教共用，助教依課程權限顯示功能
  section(
    '/teacher',
    ['TEACHER', 'STUDENT'],
    [
      page(
        'courses',
        'TeacherCourses',
        'teacherCourses',
        () => import('@/views/teacher/CourseListView.vue'),
      ),
      page(
        'ai-settings',
        'TeacherAiSettings',
        'aiSettings',
        () => import('@/views/teacher/AiSettingsView.vue'),
        { roles: ['TEACHER'] },
      ),
      page(
        'courses/:courseId',
        'TeacherCourse',
        'course',
        () => import('@/views/teacher/CourseView.vue'),
      ),
      page(
        'courses/:courseId/topics/new',
        'TeacherNewActivity',
        'newActivity',
        () => import('@/views/teacher/NewActivityView.vue'),
      ),
      page(
        'courses/:courseId/topics/:topicId/setup',
        'TeacherActivitySetup',
        'activitySetup',
        () => import('@/views/teacher/ActivitySetupView.vue'),
      ),
      page(
        'courses/:courseId/topics/:topicId',
        'TeacherPerspective',
        'perspective',
        () => import('@/views/teacher/PerspectiveView.vue'),
      ),
    ],
    { teaching: true },
  ),
  section(
    '/student',
    ['STUDENT'],
    [
      page(
        'courses',
        'StudentCourses',
        'studentCourses',
        () => import('@/views/student/CourseListView.vue'),
      ),
      page(
        'courses/:courseId',
        'StudentCourse',
        'studentCourse',
        () => import('@/views/student/CourseView.vue'),
      ),
      page(
        'courses/:courseId/topics/:topicId',
        'StudentChat',
        'chat',
        () => import('@/views/student/ChatView.vue'),
      ),
      page(
        'courses/:courseId/sessions/:sessionId/result/:tab(personal|chat|summary)?',
        'StudentReport',
        'report',
        () => import('@/views/student/ReportView.vue'),
      ),
    ],
  ),

  page('/forbidden', 'Forbidden', 'forbidden', () => import('@/views/common/ForbiddenView.vue')),
  page('/:pathMatch(.*)*', 'NotFound', 'notFound', () => import('@/views/common/NotFoundView.vue')),
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  // 有 #錨點（例如 P14 的 #model-prices）時，等頁面資料載入後再捲過去
  scrollBehavior: (to) =>
    to.hash
      ? new Promise((resolve) => setTimeout(() => resolve({ el: to.hash, top: 24 }), 400))
      : { top: 0 },
})

router.beforeEach((to) => {
  const authStore = useAuthStore()

  // 1. 需要登入但還沒登入 → 登入頁，登入後跳回原本想去的頁面
  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return { name: 'Login', query: { redirect: to.fullPath } }
  }

  // 2. 已登入卻打開登入、註冊頁 → 回到自己的首頁
  if (to.meta.guestOnly && authStore.isAuthenticated && authStore.userRole) {
    return { name: authStore.homeRoute }
  }

  // 教學端只有老師和助教能進（學生打開 /teacher 會到沒有權限頁）
  if (to.meta.teaching && authStore.isAuthenticated && !authStore.canTeach) {
    return { name: 'Forbidden' }
  }

  // 3. 身分不符（例如學生打開 /teacher）→ 沒有權限頁。管理員同時也是老師時，兩邊都能進
  if (to.meta.roles && authStore.userRole && !to.meta.roles.some((r) => authStore.hasRole(r))) {
    return { name: 'Forbidden' }
  }

  return true
})

/** 瀏覽器分頁標題（切換語言時 App.vue 也會呼叫） */
export function updateDocumentTitle(route = router.currentRoute.value) {
  const app = translate('common.appName')
  const title = route.meta.title
  document.title = title
    ? translate('common.pageTitle', { page: translate(`routes.${title}`), app })
    : app
}

router.afterEach((to) => updateDocumentTitle(to))

export default router
