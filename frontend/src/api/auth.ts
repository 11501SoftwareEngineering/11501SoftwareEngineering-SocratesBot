import { readCookie } from '@/lib/cookies'
import { apiClient } from './client'
import { translate } from '@/i18n'

/**
 * 登入、註冊、帳號相關 API。
 * 欄位名稱照 docs/API功能規格.md v0.2（帳號欄位叫 account_id）。
 */

/** 前端統一使用的角色名稱（路由 meta.roles、畫面判斷都用這個） */
export type UserRole = 'STUDENT' | 'TEACHER' | 'SUPER_ADMIN'

/** 後端實際回傳的角色字串（backend/app/core/enums.py） */
type BackendRole = 'USER' | 'TEACHER' | 'SUPERADMIN'

// 後端的學生叫 USER、管理員叫 SUPERADMIN，跟前端規範不同，只在這裡轉換一次。
const ROLE_MAP: Record<BackendRole, UserRole> = {
  USER: 'STUDENT',
  TEACHER: 'TEACHER',
  SUPERADMIN: 'SUPER_ADMIN',
}

/** 後端的 role 是陣列；萬一有多個身分，用權限最高的當「主要身分」 */
const ROLE_PRIORITY: UserRole[] = ['SUPER_ADMIN', 'TEACHER', 'STUDENT']

/**
 * 把後端的 `role`（字串陣列，例如 `["TEACHER"]`；管理員只有 `["SUPERADMIN"]`）轉成前端角色。
 * 也接受單一字串，相容舊版後端。
 */
export function toUserRoles(role: string | string[]): UserRole[] {
  const list = Array.isArray(role) ? role : [role]
  const roles = list.map((r) => ROLE_MAP[r as BackendRole]).filter((r): r is UserRole => !!r)
  return roles.length ? roles : ['STUDENT']
}

export function primaryRole(roles: UserRole[]): UserRole {
  return ROLE_PRIORITY.find((r) => roles.includes(r)) ?? 'STUDENT'
}

/** 身分的顯示名稱（跟著介面語言） */
export function roleLabel(role: UserRole) {
  return translate(`roles.${role}`)
}

export interface User {
  account_id: string
  name: string
  /** 主要身分：決定首頁、Header 顯示 */
  role: UserRole
  /** 全部身分：決定能進哪些頁面 */
  roles: UserRole[]
  preferred_language: string
  /** 管理員建立的老師帳號第一次登入時為 true，要先改密碼才能用其他功能 */
  must_change_password: boolean
}

/** POST /auth/login、GET /users/me 的回應 */
interface UserResponse {
  account_id: string
  name: string
  role: string[]
  preferred_language?: string
  must_change_password?: boolean
}

export interface LoginPayload {
  account_id: string
  password: string
}

export interface RegisterPayload {
  /** 1–64 字 */
  account_id: string
  /** 8–128 字 */
  password: string
  /** 1–128 字 */
  name: string
}

export interface ChangePasswordPayload {
  old_password: string
  /** 8–128 字 */
  new_password: string
}

export function toUser(data: UserResponse): User {
  const roles = toUserRoles(data.role)
  return {
    account_id: data.account_id,
    name: data.name,
    role: primaryRole(roles),
    roles,
    preferred_language: data.preferred_language ?? 'zh-TW',
    must_change_password: !!data.must_change_password,
  }
}

/** 介面語言（PATCH /users/me/preferences 只接受這三種） */
/** 後端偏好設定接受的語言（其他介面語言只存在瀏覽器，見 i18n/index.ts） */
export type UiLanguage = 'zh-TW' | 'en' | 'es'

export const authApi = {
  /** 登入。後端把 access token 放在回應的 Authorization header，不在 JSON 裡 */
  async login(payload: LoginPayload) {
    const res = await apiClient.post<UserResponse>('/auth/login', payload)
    const header = String(res.headers.authorization ?? '')
    const token = header.replace(/^Bearer\s+/i, '')
    return { token, user: toUser(res.data) }
  },
  register(payload: RegisterPayload) {
    return apiClient.post('/auth/register', payload)
  },
  /**
   * 登出：後端撤銷 refresh session 並清掉 cookie。失敗也沒關係，前端照樣清除登入狀態。
   * 後端規定登出要帶 X-CSRF-Token header，值等於 csrf_token cookie（double-submit CSRF，
   * 見 backend/app/middleware/csrf.py）；沒帶或不一樣會回 403，refresh session 就不會被撤銷。
   */
  logout() {
    // csrf_token：後端登入時設定的 cookie（不是 HttpOnly，前端讀得到；backend/app/core/cookies.py）
    const csrf = readCookie('csrf_token')
    return apiClient.post('/auth/logout', null, {
      headers: csrf ? { 'X-CSRF-Token': csrf } : undefined,
    })
  },
  async restore(mockToken: string | null) {
    const res = await apiClient.get<UserResponse>('/users/me', {
      headers: mockToken ? { Authorization: 'Bearer ' + mockToken } : {},
    })
    const header = String(res.headers.authorization ?? '')
    const token = mockToken ?? /^Bearer +([^ ]+)$/i.exec(header)?.[1]
    return { token, user: toUser(res.data) }
  },
  async getMe() {
    const res = await apiClient.get<UserResponse>('/users/me')
    return toUser(res.data)
  },
  changePassword(payload: ChangePasswordPayload) {
    return apiClient.put<{ message: string }>('/auth/password', payload)
  },
  /** 更新介面語言 */
  async updatePreferences(preferred_language: UiLanguage) {
    const res = await apiClient.patch<{ preferred_language: UiLanguage; message: string }>(
      '/users/me/preferences',
      { preferred_language },
    )
    return res.data
  },
}
