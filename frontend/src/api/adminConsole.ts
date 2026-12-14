import type { UsageStage } from './ai'
import { apiClient } from './client'

/**
 * 管理員主控台：帳號（學生／老師／管理員分頁；新增、改名、重設密碼、刪除）、
 * 所有課程（刪除、將成員退出）、AI 使用狀況與事件。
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

/** 一次 AI 呼叫的狀態：pending 是還在進行中 */
export type AdminAiStatus = 'pending' | 'success' | 'failed'
/** 系統 key（專案付費）或老師自己的 key */
export type AdminAiKeySource = 'server' | 'teacher'

/**
 * 老師使用狀況的一列。每次呼叫都計入課程建立老師。
 * tokens 算所有 key；成本只算系統 key（老師自有 key 的花費不給管理員看）。
 * 用量不明時是 null（不是 0）；失敗率是 失敗 ÷ 已結束的呼叫，沒有已結束的呼叫時是 null。
 */
export interface AdminAiTeacherRow {
  teacher: AdminPerson
  api_key_configured: boolean
  request_count: number
  total_tokens: number | null
  server_cost_usd: number | null
  failed_count: number
  failure_rate: number | null
  last_used_at: string | null
}

export interface AdminAiEvent {
  id: string
  started_at: string
  teacher: AdminPerson
  /** 課程已刪除時是 null */
  course: { id: string; name: string } | null
  /** 這次呼叫服務的活動；舊資料或活動已刪除時是 null */
  topic: AdminTopicRef | null
  /** 學生端（對話、查詢小幫手、報告）的呼叫才有 */
  session_id: string | null
  stage: UsageStage
  task: string
  model_id: string
  credential_source: AdminAiKeySource
  status: AdminAiStatus
  /** 例如 http_429、timeout、schema_validation */
  error_reason: string | null
  http_status: number | null
  latency_ms: number | null
  total_tokens: number | null
  /** 老師自有 key 的呼叫一律是 null（花費只有老師本人看得到） */
  cost_usd: number | null
  /** 原始輸入輸出還在（保留期限內） */
  has_payload: boolean
}

export interface AdminTopicRef {
  id: string
  title: string
}

/** GET /admin/ai/events/{id}：一次 AI 呼叫和送出、收到的原始內容（金鑰已遮蔽） */
export interface AdminAiEventDetail extends AdminAiEvent {
  /** 送給 AI 的 JSON（model、messages…）；超過保留期限後是 null */
  request_json: Record<string, unknown> | null
  /** AI 回傳的原始內容；沒有回應或超過保留期限時是 null */
  response_text: string | null
  response_truncated: boolean
  payload_expired: boolean
  retention_days: number
}

export interface AdminSessionMessage {
  id: string
  sender: 'student' | 'ai' | string
  content: string
  created_at: string
}

/** 查詢小幫手的問答；quote 是學生引用的對話內容 */
export interface AdminSessionLookup extends AdminSessionMessage {
  quote: string | null
}

/** GET /admin/sessions/{id}：學生的完整對話、查詢小幫手紀錄和這段對話的 AI 呼叫 */
export interface AdminSessionDetail {
  id: string
  student: AdminPerson
  course: { id: string; name: string }
  topic: AdminTopicRef
  status: string
  outcome: string
  goal_reached: boolean
  ending_reason: string | null
  started_at: string
  completed_at: string | null
  ended_at: string | null
  messages: AdminSessionMessage[]
  lookups: AdminSessionLookup[]
  ai_events: AdminAiEvent[]
}

/** 符合篩選條件的所有事件的統計（不只目前這一頁） */
export interface AdminAiEventStats {
  request_count: number
  /** 老師自有 key 和系統 key 各自的 tokens */
  teacher_tokens: number | null
  server_tokens: number | null
  /** 只算系統 key */
  server_cost_usd: number | null
  failed_count: number
  failure_rate: number | null
}

export interface AdminAiEventPage extends AdminPage<AdminAiEvent> {
  stats: AdminAiEventStats
}

/** 日期是台北時間的 YYYY-MM-DD，當天包含在內；省略代表不限 */
export interface AdminAiDateParams {
  start?: string
  end?: string
}

export interface AdminAiEventParams extends AdminAiDateParams {
  teacher_id?: string
  course_id?: string
  topic_id?: string
  session_id?: string
  status?: Exclude<AdminAiStatus, 'pending'>
  stage?: UsageStage
  page?: number
  page_size?: number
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
  aiTeachers: (params: AdminAiDateParams) =>
    ['adminConsole', 'aiTeachers', compact(params)] as const,
  aiEvents: (params: AdminAiEventParams) => ['adminConsole', 'aiEvents', compact(params)] as const,
  aiEvent: (id: string) => ['adminConsole', 'aiEvent', id] as const,
  session: (id: string) => ['adminConsole', 'session', id] as const,
  users: (params: AdminUserListParams) => ['adminConsole', 'users', compact(params)] as const,
  user: (id: string) => ['adminConsole', 'user', id] as const,
  courses: (params: AdminListParams) => ['adminConsole', 'courses', compact(params)] as const,
  course: (id: string) => ['adminConsole', 'course', id] as const,
  incidentAnalysis: (id: string) => ['adminConsole', 'incidentAnalysis', id] as const,
}

export type IncidentStatus = 'queued' | 'collecting' | 'analyzing' | 'done' | 'failed'
export const ACTIVE_INCIDENT_STATUSES: IncidentStatus[] = ['queued', 'collecting', 'analyzing']
export type IncidentMode =
  'MODE_CLIENT_CONFIG' | 'MODE_DATABASE_LOGIC' | 'MODE_PERFORMANCE_CONCURRENCY'

interface IncidentEvidence {
  trigger: { method: string; route: string; status_code: number | null; duration_ms: number }
}
interface IncidentTriage {
  mode: IncidentMode
  keywords: string[]
  primary_error: string
}
interface IncidentFindings {
  category: string
  root_cause: string
  location: { file: string; function: string; line: number }
  fix: string
  expected_signature: { status_code: number; error_fragment: string }
}
interface IncidentBase {
  id: string
  trace_id: string
  created_at: string
  finished_at: string | null
  error: null
  evidence: null
  triage: null
  analysis: null
  script: null
}
interface IncidentPending extends IncidentBase {
  status: 'queued' | 'collecting'
}
interface IncidentAnalyzing extends Omit<IncidentBase, 'evidence'> {
  status: 'analyzing'
  evidence: IncidentEvidence | null
}
export interface IncidentDone extends Omit<
  IncidentBase,
  'evidence' | 'triage' | 'analysis' | 'script'
> {
  status: 'done'
  evidence: IncidentEvidence
  triage: IncidentTriage
  analysis: IncidentFindings
  script: string
}
interface IncidentFailed extends Omit<IncidentBase, 'error' | 'evidence'> {
  status: 'failed'
  error: string
  evidence: IncidentEvidence | null
}
/**
 * Each status carries what the backend guarantees for it (Incident._fields_match_status).
 * Only the fields the page shows; the downloaded JSON is the whole response.
 */
export type IncidentAnalysis = IncidentPending | IncidentAnalyzing | IncidentDone | IncidentFailed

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
  /** 每位老師的 AI 使用狀況（含沒設定 API、沒用過的老師） */
  async getAiTeachers(params: AdminAiDateParams = {}) {
    const res = await apiClient.get<AdminAiTeacherRow[]>('/admin/ai/teachers', {
      params: compact(params),
    })
    return res.data
  },
  /** AI 事件列表（新的在前）＋符合篩選條件的統計 */
  async getAiEvents(params: AdminAiEventParams) {
    const res = await apiClient.get<AdminAiEventPage>('/admin/ai/events', {
      params: compact(params),
    })
    return res.data
  },
  /** 一次 AI 呼叫的原始輸入輸出 */
  async getAiEvent(eventId: string) {
    const res = await apiClient.get<AdminAiEventDetail>(`/admin/ai/events/${enc(eventId)}`)
    return res.data
  },
  /** 學生的完整對話 */
  async getSession(sessionId: string) {
    const res = await apiClient.get<AdminSessionDetail>(`/admin/sessions/${enc(sessionId)}`)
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
  async startIncidentAnalysis(traceId: string) {
    const res = await apiClient.post<IncidentAnalysis>('/admin/incident-analyses', {
      trace_id: traceId,
    })
    return res.data
  },
  /** 404 an hour after the analysis ends. */
  async getIncidentAnalysis(id: string) {
    const res = await apiClient.get<IncidentAnalysis>(`/admin/incident-analyses/${enc(id)}`)
    return res.data
  },
}
