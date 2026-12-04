import { apiClient } from './client'

/**
 * 管理員主控台：帳號（學生／老師／管理員分頁；新增、改名、重設密碼、刪除）、
 * 所有課程（刪除、將成員退出）、全系統 AI 用量。
 * 欄位名稱照 docs/API功能規格.md「管理員」。
 */

/** 資料庫裡的身分（管理員帳號在資料庫仍是 USER 或 TEACHER） */
export type AdminAccountRole = 'USER' | 'TEACHER'
/** 帳號管理的分頁：ADMIN 是設定檔的超級管理員，不會出現在學生、老師分頁 */
export type AdminAccountTab = AdminAccountRole | 'ADMIN'
export const ADMIN_ACCOUNT_TABS: AdminAccountTab[] = ['USER', 'TEACHER', 'ADMIN']

export interface AdminPage<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface AdminUserPage extends AdminPage<AdminUser> {
  /** 各分頁符合目前關鍵字的人數（分頁上的數字） */
  counts: Record<AdminAccountTab, number>
}

export interface AdminUser {
  id: string
  account_id: string
  name: string
  role: AdminAccountRole
  is_super_admin: boolean
  must_change_password: boolean
  course_count: number
  created_at: string
}

export interface AdminUserCourse {
  course_id: string
  course_name: string
  /** TEACHER（授課）、STUDENT、TA */
  course_role: string
  joined_at: string | null
  left_at: string | null
}

export interface AdminUserDetail extends AdminUser {
  courses: AdminUserCourse[]
}

export interface AdminPerson {
  id: string
  account_id: string
  name: string
}

export interface AdminCourse {
  id: string
  name: string
  creator: AdminPerson
  instructors: AdminPerson[]
  student_count: number
  topic_count: number
  created_at: string
}

export interface AdminCourseDetail extends AdminCourse {
  description: string | null
  invitation_code: string
  /** 目前在課程中的學生和助教（已退出的不列出） */
  members: { user: AdminPerson; role: string; joined_at: string }[]
  topics: { id: string; title: string; stage: string; session_count: number; created_at: string }[]
}

/** 本月某位老師的 AI 用量（用量不明時是 null，不是 0） */
export interface AdminAiTeacherUsage {
  teacher: AdminPerson
  request_count: number
  total_tokens: number | null
  cost_usd: number | null
  failed_count: number
}

/** 本月全系統 AI 用量：總覽數字＋依老師（花費高的在前）。包含系統 key 與老師自己 key 的呼叫，計入課程建立老師 */
export interface AdminAiUsage {
  /** 例如 "2026-12" */
  month: string
  updated_at: string | null
  request_count: number
  total_tokens: number | null
  cost_usd: number | null
  /** 已結束但不是 2xx 的呼叫 */
  failed_count: number
  teacher_count: number
  teachers: AdminAiTeacherUsage[]
}

export interface AdminListParams {
  q?: string
  page?: number
  page_size?: number
}

export interface AdminUserListParams extends AdminListParams {
  role: AdminAccountTab
}

export const ADMIN_PAGE_SIZE = 20

/** 把空字串、undefined 拿掉，避免送出 `q=` */
function compact<T extends object>(params: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== ''),
  ) as Partial<T>
}

export const adminConsoleKeys = {
  all: ['adminConsole'] as const,
  aiUsage: ['adminConsole', 'aiUsage'] as const,
  users: (params: AdminUserListParams) => ['adminConsole', 'users', compact(params)] as const,
  user: (id: string) => ['adminConsole', 'user', id] as const,
  courses: (params: AdminListParams) => ['adminConsole', 'courses', compact(params)] as const,
  course: (id: string) => ['adminConsole', 'course', id] as const,
}

export interface AdminUserCreatePayload {
  account_id: string
  name: string
  role: AdminAccountRole
}

/** 建立帳號後回傳的一次性初始密碼，只會出現這一次 */
export interface AdminUserCreated {
  account_id: string
  name: string
  role: AdminAccountRole
  password: string
  message: string
}

const enc = encodeURIComponent

export const adminConsoleApi = {
  /** 本月全系統 AI 用量（總覽＋依老師） */
  async getAiUsage() {
    const res = await apiClient.get<AdminAiUsage>('/admin/ai/usage')
    return res.data
  },
  async getUsers(params: AdminUserListParams) {
    const res = await apiClient.get<AdminUserPage>('/admin/users', {
      params: compact(params),
    })
    return res.data
  },
  async getUser(userId: string) {
    const res = await apiClient.get<AdminUserDetail>(`/admin/users/${encodeURIComponent(userId)}`)
    return res.data
  },
  /** 修改學生或老師的姓名 */
  async renameUser(userId: string, name: string) {
    const res = await apiClient.patch<AdminUser>(`/admin/users/${encodeURIComponent(userId)}`, {
      name,
    })
    return res.data
  },
  /** 重設學生或老師密碼：回傳新的一次性初始密碼，下次登入要修改 */
  async resetUserPassword(userId: string) {
    const res = await apiClient.post<{ password: string; message: string }>(
      `/admin/users/${encodeURIComponent(userId)}/reset-password`,
    )
    return res.data
  },
  /** 建立學生或老師，回傳一次性初始密碼 */
  async createUser(payload: AdminUserCreatePayload) {
    const res = await apiClient.post<AdminUserCreated>('/admin/users', payload)
    return res.data
  },
  /** 刪除學生（連同對話、報告）或老師（連同他建立的課程） */
  async deleteUser(userId: string) {
    await apiClient.delete(`/admin/users/${enc(userId)}`)
  },
  async getCourses(params: AdminListParams) {
    const res = await apiClient.get<AdminPage<AdminCourse>>('/admin/courses', {
      params: compact(params),
    })
    return res.data
  },
  async getCourse(courseId: string) {
    const res = await apiClient.get<AdminCourseDetail>(
      `/admin/courses/${encodeURIComponent(courseId)}`,
    )
    return res.data
  },
  /** 刪除課程（連同活動、對話、成員） */
  async deleteCourse(courseId: string) {
    await apiClient.delete(`/admin/courses/${enc(courseId)}`)
  },
  /** 將學生或助教退出課程 */
  async removeCourseMember(courseId: string, userId: string) {
    await apiClient.delete(`/admin/courses/${enc(courseId)}/members/${enc(userId)}`)
  },
}
