import { isAxiosError } from 'axios'
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { authApi, type LoginPayload, type User, type UserRole } from '@/api/auth'
import { coursesApi, type CourseSummary } from '@/api/courses'
import { queryClient } from '@/queryClient'
import router from '@/router'

export type { User, UserRole } from '@/api/auth'

/** 各角色登入後的首頁 */
export const HOME_ROUTE: Record<UserRole, string> = {
  STUDENT: 'StudentCourses',
  TEACHER: 'TeacherCourses',
  SUPER_ADMIN: 'AdminUsers',
}

/**
 * 登入後的首頁。和 Prototype 一樣：學生帳號只要在某門課當助教，就先進教學端（老師的我的課程），
 * 學生課程從頁首的「學生課程」切換。
 */
export function homeRouteFor(role: UserRole, hasTaAssignments = false): string {
  return role === 'STUDENT' && hasTaAssignments ? 'TeacherCourses' : HOME_ROUTE[role]
}

export const useAuthStore = defineStore(
  'auth',
  () => {
    const token = ref<string | null>(null)
    const mock = import.meta.env.VITE_USE_MOCK === 'true'
    const sessionKey = mock ? 'mock:session' : 'session:active'
    const expiredTabKey = 'session:expired-tab'

    // 瀏覽器若禁用儲存，仍允許在本頁使用記憶體中的登入狀態。
    function withStorage<T>(action: () => T) {
      try {
        return action()
      } catch {
        return undefined
      }
    }

    function clearConsent() {
      for (let i = localStorage.length - 1; i >= 0; i--) {
        const key = localStorage.key(i)
        if (key?.startsWith('chat:consent-declined:')) localStorage.removeItem(key)
      }
    }
    const user = ref<User | null>(null)
    /** 登入過期被踢回登入頁時，登入頁要顯示提示 */
    const sessionExpired = ref(false)
    /**
     * 第一次登入（must_change_password）時記住登入用的初始密碼，
     * 「設定首次登入密碼」就不用再輸入一次原密碼。只放在記憶體、不存 localStorage，改完就清掉。
     */
    const initialPassword = ref<string | null>(null)
    /**
     * 這個學生帳號是不是某門課的助教。後端沒有 has_ta_assignments 欄位（Prototype 有），
     * 用 GET /courses 的 my_role 判斷：登入時查一次，之後每次拿到課程列表都更新。
     */
    const hasTaAssignments = ref(false)

    const isAuthenticated = computed(() => !!token.value)
    const userRole = computed(() => user.value?.role ?? null)
    /** 全部身分（管理員只有 SUPER_ADMIN）。舊版存下來的資料沒有 roles，用 role 補 */
    const userRoles = computed<UserRole[]>(() =>
      user.value ? (user.value.roles ?? [user.value.role]) : [],
    )
    const mustChangePassword = computed(() => !!user.value?.must_change_password)
    /** 能不能進教學端（老師，或當助教的學生） */
    const canTeach = computed(
      () =>
        userRole.value === 'TEACHER' || (userRole.value === 'STUDENT' && hasTaAssignments.value),
    )
    const homeRoute = computed(() =>
      userRole.value ? homeRouteFor(userRole.value, hasTaAssignments.value) : 'Home',
    )

    function syncTaAssignments(courses: CourseSummary[]) {
      hasTaAssignments.value = courses.some((c) => c.my_role === 'ta')
    }

    /** 學生帳號重新查一次有沒有助教課程；查不到就維持原狀 */
    async function refreshTaAssignments() {
      if (userRole.value !== 'STUDENT') {
        hasTaAssignments.value = false
        return
      }
      try {
        syncTaAssignments(await coursesApi.list())
      } catch {
        // 401 由 api/client.ts 處理；其他錯誤不影響登入
      }
    }

    function setAuth(newToken: string, userData: User) {
      token.value = newToken
      user.value = userData
      sessionExpired.value = false
      withStorage(() => {
        if (mock) sessionStorage.setItem(sessionKey, newToken)
        else localStorage.setItem(sessionKey, '1')
        sessionStorage.removeItem(expiredTabKey)
      })
    }

    /** 後端自動續期後換上新的 token（api/client.ts 呼叫） */
    function setToken(newToken: string) {
      if (!token.value) return
      token.value = newToken
    }

    function hasRole(role: UserRole) {
      return userRoles.value.includes(role)
    }

    async function login(payload: LoginPayload) {
      const { token: newToken, user: userData } = await authApi.login(payload)
      queryClient.clear()
      withStorage(clearConsent)
      setAuth(newToken, userData)
      initialPassword.value = userData.must_change_password ? payload.password : null
      hasTaAssignments.value = false
      if (!userData.must_change_password) await refreshTaAssignments()
      return userData
    }

    /** expired：保留所有分頁共用的登入標記，只在這個分頁記下已過期（見 logout） */
    function clearAuth(expired = false) {
      token.value = null
      user.value = null
      initialPassword.value = null
      hasTaAssignments.value = false
      withStorage(() => {
        if (mock) sessionStorage.removeItem(sessionKey)
        else if (!expired) localStorage.removeItem(sessionKey)
        clearConsent()
        if (expired) sessionStorage.setItem(expiredTabKey, '1')
        else sessionStorage.removeItem(expiredTabKey)
      })
      // 換帳號前把快取清掉，避免看到上一個人的資料
      queryClient.clear()
    }

    async function logout(options: { expired?: boolean } = {}) {
      if (!options.expired && token.value) {
        // 通知後端清掉 refresh cookie；失敗也照樣登出
        await authApi.logout().catch(() => undefined)
      }
      const wasLoggedIn = !!token.value
      // 過期的可能只有這個分頁：別的分頁也許已經換帳號登入，清掉標記會讓它重新整理後被登出。
      // 這個分頁要重新登入才能繼續用，重新整理也不能變成別的帳號。
      clearAuth(options.expired)
      sessionExpired.value = !!options.expired && wasLoggedIn
      const current = router.currentRoute.value
      const redirect = options.expired && current.name !== 'Login' ? current.fullPath : undefined
      return router.replace({ name: 'Login', query: redirect ? { redirect } : undefined })
    }

    // 啟動時只信任後端確認的身分，舊版儲存的 token 和個資直接移除。
    async function restoreSession() {
      const expiredHere = withStorage(() => sessionStorage.getItem(expiredTabKey))
      const marker = withStorage(() => {
        const legacy = localStorage.getItem('access_token') !== null
        localStorage.removeItem('auth')
        localStorage.removeItem('access_token')
        if (legacy) clearConsent()
        if (mock) return sessionStorage.getItem(sessionKey)
        if (legacy) localStorage.setItem(sessionKey, '1')
        return localStorage.getItem(sessionKey)
      })
      if (!marker || expiredHere) return
      const mockToken = mock ? marker : null
      try {
        const session = await authApi.restore(mockToken)
        if (!session.token) return clearAuth()
        setAuth(session.token, session.user)
        if (!mustChangePassword.value) await refreshTaAssignments()
      } catch (error) {
        // 暫時離線時保持未登入，待下次載入再試。
        if (isAxiosError(error) && error.response?.status === 401) clearAuth()
      }
    }

    function requirePasswordChange() {
      if (user.value) user.value = { ...user.value, must_change_password: true }
    }

    function markPasswordChanged() {
      if (user.value) user.value = { ...user.value, must_change_password: false }
      initialPassword.value = null
      // 改密碼前被擋掉（403）的資料重新抓一次
      void queryClient.invalidateQueries()
      void refreshTaAssignments()
    }

    return {
      token,
      user,
      sessionExpired,
      initialPassword,
      hasTaAssignments,
      canTeach,
      homeRoute,
      isAuthenticated,
      userRole,
      userRoles,
      mustChangePassword,
      setAuth,
      setToken,
      hasRole,
      syncTaAssignments,
      refreshTaAssignments,
      login,
      logout,
      restoreSession,
      requirePasswordChange,
      markPasswordChanged,
    }
  },
  {
    persist: false,
  },
)
