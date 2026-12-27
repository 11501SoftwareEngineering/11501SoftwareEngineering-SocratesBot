import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { createApp, nextTick } from 'vue'
import { createPinia, disposePinia, setActivePinia } from 'pinia'
import piniaPluginPersistedstate from 'pinia-plugin-persistedstate'
import { AxiosError, type AxiosAdapter } from 'axios'
import { isCancelledError } from '@tanstack/vue-query'
import { authApi } from '@/api/auth'
import { apiClient } from '@/api/client'
import { queryClient } from '@/queryClient'
import router from '@/router'
import { useAuthStore, type User } from '../auth'

const student: User = {
  account_id: 'student-1',
  name: 'Student',
  role: 'STUDENT',
  roles: ['STUDENT'],
  preferred_language: 'zh-TW',
  must_change_password: false,
}
const coursePath = '/student/courses/course-1/topics'

function errorResponse(status: number) {
  const error = new AxiosError('Request failed', AxiosError.ERR_BAD_REQUEST)
  const adapter: AxiosAdapter = async (config) => {
    error.config = config
    error.response = {
      config,
      data: { detail: 'Request failed' },
      headers: {},
      status,
      statusText: '',
    }
    throw error
  }
  return { error, adapter }
}

describe('session cleanup', () => {
  let pinia: ReturnType<typeof createPinia>
  let authStore: ReturnType<typeof useAuthStore>

  beforeEach(async () => {
    localStorage.clear()
    sessionStorage.clear()
    queryClient.clear()
    pinia = createPinia().use(piniaPluginPersistedstate)
    createApp({}).use(pinia)
    setActivePinia(pinia)
    authStore = useAuthStore()
    // 登出時會通知後端，測試裡不真的打 API
    vi.spyOn(authApi, 'logout').mockResolvedValue({} as never)
    authStore.setAuth('expired-token', student)
    await nextTick()
    await router.push('/student/courses')
    await router.isReady()
  })

  afterEach(() => {
    queryClient.clear()
    disposePinia(pinia)
    localStorage.clear()
    vi.restoreAllMocks()
  })

  it('keeps credentials and the profile out of localStorage after login', async () => {
    await authStore.logout()
    const user: User = { ...student, role: 'TEACHER', roles: ['TEACHER'] }
    vi.spyOn(authApi, 'login').mockResolvedValue({ token: 'login-token', user })
    await authStore.login({ account_id: user.account_id, password: 'test-password' })
    await nextTick()
    expect(authStore.token).toBe('login-token')
    expect(authStore.user).toEqual(user)
    expect(localStorage.getItem('session:active')).toBe('1')
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(localStorage.getItem('auth')).toBeNull()
    expect(JSON.stringify(localStorage)).not.toMatch(/login-token|student-1|test-password/)
  })

  it('restores from a cookie without trusting legacy credentials', async () => {
    await authStore.logout()
    localStorage.setItem('access_token', 'obsolete')
    localStorage.setItem('auth', JSON.stringify({ token: 'obsolete', user: student }))
    const restore = vi
      .spyOn(authApi, 'restore')
      .mockResolvedValue({ token: 'fresh', user: { ...student, role: 'TEACHER' } })
    await authStore.restoreSession()
    expect(restore).toHaveBeenCalledWith(null)
    expect(authStore.token).toBe('fresh')
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(localStorage.getItem('auth')).toBeNull()
    await authStore.logout()
    await authStore.restoreSession()
    expect(restore).toHaveBeenCalledTimes(1)
  })

  const endSession = {
    'manual logout': () => authStore.logout(),
    'API 401': async () => {
      const { adapter, error } = errorResponse(401)
      await expect(apiClient.get(coursePath, { adapter })).rejects.toBe(error)
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/login'))
    },
  }

  it.each(['manual logout', 'API 401'] as const)(
    '%s clears Pinia, persisted credentials, and query/mutation caches before redirecting',
    async (trigger) => {
      queryClient.setQueryData(['student', 'course', 'course-1'], { name: 'Private course' })
      queryClient.setQueryData(['teacher', 'courses'], [student])
      queryClient.getMutationCache().build(queryClient, { mutationKey: ['student', 'join-course'] })
      expect(localStorage.getItem('auth')).toBeNull()
      expect(localStorage.getItem('access_token')).toBeNull()
      localStorage.setItem('chat:consent-declined:s1', '1')
      localStorage.setItem('ui:language', 'en')

      await endSession[trigger]()
      await nextTick()

      expect(authStore.token).toBeNull()
      expect(authStore.user).toBeNull()
      expect(authStore.isAuthenticated).toBe(false)
      expect(authStore.userRole).toBeNull()
      expect(localStorage.getItem('access_token')).toBeNull()
      expect(queryClient.getQueryCache().getAll()).toHaveLength(0)
      expect(queryClient.getMutationCache().getAll()).toHaveLength(0)
      expect(router.currentRoute.value.path).toBe('/login')

      // A page reload must not restore the expired session from persisted Pinia state.
      expect(localStorage.getItem('chat:consent-declined:s1')).toBeNull()
      expect(localStorage.getItem('ui:language')).toBe('en')
      await authStore.restoreSession()
      expect(authStore.token).toBeNull()
      expect(authStore.user).toBeNull()
      const { adapter, error } = errorResponse(403)
      await expect(apiClient.get(coursePath, { adapter })).rejects.toBe(error)
      expect(error.config?.headers.Authorization).toBeUndefined()
    },
  )

  it.each(['manual logout', 'API 401'] as const)(
    '%s cancels pending queries and keeps late results out of the next session',
    async (trigger) => {
      let signal: AbortSignal | undefined
      let finishRequest!: (value: string) => void
      const queryKey = ['student', 'course', 'course-1']
      const pendingQuery = queryClient.fetchQuery({
        queryKey,
        retry: false,
        queryFn: (context) => {
          signal = context.signal
          return new Promise<string>((resolve) => {
            finishRequest = resolve
          })
        },
      })
      // Attach the rejection handler before cleanup cancels the pending query.
      const cancelled = pendingQuery.catch((error) => error)
      expect(signal?.aborted).toBe(false)

      await endSession[trigger]()

      expect(signal?.aborted).toBe(true)
      expect(isCancelledError(await cancelled)).toBe(true)
      authStore.setAuth('new-token', { ...student, account_id: 'student-2' })
      queryClient.setQueryData(queryKey, 'New account course')
      finishRequest('Old account course')
      await flushPromises()
      expect(queryClient.getQueryData(queryKey)).toBe('New account course')
    },
  )

  it('an expired tab keeps the login marker that other tabs share', async () => {
    await endSession['API 401']()
    expect(authStore.token).toBeNull()
    expect(localStorage.getItem('session:active')).toBe('1')
  })

  it('an expired tab goes back to login on reload instead of restoring the shared login', async () => {
    await endSession['API 401']()
    const restore = vi.spyOn(authApi, 'restore')
    await authStore.restoreSession()
    expect(restore).not.toHaveBeenCalled()
    expect(authStore.token).toBeNull()
  })

  it('a new tab still restores the login another tab left behind', async () => {
    await endSession['API 401']()
    sessionStorage.clear()
    const user = { ...student, account_id: 'student-2' }
    vi.spyOn(authApi, 'restore').mockResolvedValue({ token: 'other-tab', user })
    await authStore.restoreSession()
    expect(authStore.user?.account_id).toBe('student-2')
  })

  it('signing in again in the expired tab clears its expired mark', async () => {
    await endSession['API 401']()
    authStore.setAuth('new-token', student)
    expect(sessionStorage.getItem('session:expired-tab')).toBeNull()
  })

  it('manual logout clears the shared login marker', async () => {
    await authStore.logout()
    expect(localStorage.getItem('session:active')).toBeNull()
  })

  it('retries once with the new token when a 401 belongs to a replaced one', async () => {
    const seen: unknown[] = []
    const adapter: AxiosAdapter = async (config) => {
      seen.push(config.headers.Authorization)
      if (seen.length === 1) {
        authStore.setToken('new-token') // 改密碼的回應先到
        return errorResponse(401).adapter(config)
      }
      return { config, data: 'ok', headers: {}, status: 200, statusText: '' }
    }
    const response = await apiClient.get(coursePath, { adapter })
    expect(response.data).toBe('ok')
    expect(seen).toEqual(['Bearer expired-token', 'Bearer new-token'])
    expect(authStore.token).toBe('new-token')
  })

  it('signs out when the retry with the new token is also refused', async () => {
    let calls = 0
    const adapter: AxiosAdapter = async (config) => {
      if (++calls === 1) authStore.setToken('new-token')
      return errorResponse(401).adapter(config)
    }
    await expect(apiClient.get(coursePath, { adapter })).rejects.toBeInstanceOf(AxiosError)
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/login'))
    expect(calls).toBe(2)
    expect(authStore.token).toBeNull()
  })

  it.each([403, 500])('preserves the session and cache for HTTP %s', async (status) => {
    const { adapter, error } = errorResponse(status)
    queryClient.setQueryData(['student', 'course', 'course-1'], 'Private course')

    await expect(apiClient.get(coursePath, { adapter })).rejects.toBe(error)

    expect(authStore.token).toBe('expired-token')
    expect(authStore.user).toEqual(student)
    expect(localStorage.getItem('access_token')).toBeNull()
    expect(queryClient.getQueryData(['student', 'course', 'course-1'])).toBe('Private course')
    expect(router.currentRoute.value.path).toBe('/student/courses')
  })

  it('handles concurrent 401 responses without the login guard restoring a protected route', async () => {
    const first = errorResponse(401)
    const second = errorResponse(401)
    const results = await Promise.allSettled([
      apiClient.get(coursePath, { adapter: first.adapter }),
      apiClient.get(coursePath, { adapter: second.adapter }),
    ])

    expect(results).toEqual([
      { status: 'rejected', reason: first.error },
      { status: 'rejected', reason: second.error },
    ])
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/login'))
    expect(authStore.isAuthenticated).toBe(false)
    await router.push('/student/courses')
    expect(router.currentRoute.value.path).toBe('/login')
    expect(router.currentRoute.value.query.redirect).toBe('/student/courses')
  })
})
