/**
 * 假後端：用 MSW 在瀏覽器攔截 /api/v1/... 的請求，回傳假資料。
 * 前端程式完全不用改，後端做好後把 VITE_USE_MOCK 關掉就會打真的 API。
 *
 * 路徑和回傳格式照 docs/API功能規格.md v0.2。
 * 規格還沒定案的地方照前端採用的做法（見 docs/頁面API對照.md），例如：
 *   refine 帶畫面上的 setup、AI 產生的結果不存檔；發布題目帶 setup。
 * 錯誤訊息用後端的英文原文，畫面上會由 lib/utils.ts 翻成中文。
 */
import { delay, http, HttpResponse } from 'msw'
import type { CourseRole, TaPermission } from '@/api/courses'
import type { EndAction, GenerationStatus, PersonalReport } from '@/api/sessions'
import type { LookupMessage } from '@/api/lookups'
import type { SummaryText } from '@/api/summaries'
import type { TopicSetup } from '@/api/topics'
import {
  MODEL_ID_MAX,
  MODEL_ID_PATTERN,
  USAGE_STAGES,
  type ModelTestReason,
  type UsageStage,
} from '@/api/ai'
import { mockOpening, mockRefine, mockReply, mockReport, mockSetup } from './ai'
import {
  db,
  DEMO_PASSWORD,
  newId,
  newInviteCode,
  secureRandomString,
  type DbAiEvent,
  type DbAiSettings,
  type DbCourse,
  type DbRole,
  type DbSession,
  type DbSummary,
  type DbTopic,
  type DbUser,
} from './db'
import { scenarios, type ApiGroup } from './scenarios'

const BASE = '*/api/v1'

type Method = 'get' | 'post' | 'put' | 'patch' | 'delete'
interface Info {
  request: Request
  params: Record<string, string | undefined>
  /** 情境設成「空資料」時為 true（只有 GET） */
  empty: boolean
}

// ---------- 共用小工具 ----------

/** 管理員主控台：分頁（page、page_size 跟真後端一樣從 1 開始、預設 20） */
function paginate<T>(all: T[], url: URL) {
  const page = Math.max(1, Number(url.searchParams.get('page') ?? 1))
  const pageSize = Math.min(100, Math.max(1, Number(url.searchParams.get('page_size') ?? 20)))
  return {
    items: all.slice((page - 1) * pageSize, page * pageSize),
    total: all.length,
    page,
    page_size: pageSize,
  }
}

/** 事件時間換成台北日期（YYYY-MM-DD），跟後端一樣用台北時間判斷日期範圍 */
const taipeiDay = (iso: string) =>
  new Date(iso).toLocaleDateString('sv-SE', { timeZone: 'Asia/Taipei' })

/** ?start=&end=（台北日期，兩端都包含）範圍內的 AI 事件 */
function aiEventsInRange(url: URL) {
  const start = url.searchParams.get('start')
  const end = url.searchParams.get('end')
  return db.aiEvents.filter((e) => {
    const d = taipeiDay(e.started_at)
    return (!start || d >= start) && (!end || d <= end)
  })
}

/**
 * AI 事件的統計，規則同後端：tokens 算所有 key，成本只算系統 key（老師自有 key 的花費不給管理員看）；
 * 成功的呼叫缺少 token 或成本時那一項是 null；失敗但沒有用量、還在進行中的呼叫不影響總和。
 * 失敗率 = 失敗 ÷ 已結束的呼叫。
 */
function aiTotals(events: DbAiEvent[]) {
  const known = (pick: (e: DbAiEvent) => number | null, only?: (e: DbAiEvent) => boolean) => {
    const rows = only ? events.filter(only) : events
    if (rows.some((e) => e.status === 'success' && pick(e) === null)) return null
    return rows.reduce((n, e) => n + (pick(e) ?? 0), 0)
  }
  const server = (e: DbAiEvent) => e.credential_source === 'server'
  const teacher = (e: DbAiEvent) => e.credential_source === 'teacher'
  const failed = events.filter((e) => e.status === 'failed').length
  const completed = events.filter((e) => e.status !== 'pending').length
  return {
    request_count: events.length,
    total_tokens: known((e) => e.total_tokens),
    teacher_tokens: known((e) => e.total_tokens, teacher),
    server_tokens: known((e) => e.total_tokens, server),
    server_cost_usd: known((e) => e.cost_usd, server),
    failed_count: failed,
    failure_rate: completed ? failed / completed : null,
  }
}

/** 事件列表的統計：tokens 依 key 分開，不給總 tokens（同後端） */
function eventStats(events: DbAiEvent[]) {
  const { total_tokens: _totalTokens, ...stats } = aiTotals(events)
  return stats
}

/** 帳號管理的分頁：超級管理員只放在「管理員」 */
function adminTab(u: DbUser): 'USER' | 'TEACHER' | 'ADMIN' {
  return u.role === 'SUPERADMIN' ? 'ADMIN' : u.role
}

/** 真後端的超級管理員是設定檔帳號，資料庫身分仍是 USER */
function adminUserRow(u: DbUser) {
  return {
    id: u.id,
    account_id: u.account_id,
    name: u.name,
    role: u.role === 'SUPERADMIN' ? 'USER' : u.role,
    is_super_admin: u.role === 'SUPERADMIN',
    must_change_password: u.must_change_password,
    course_count:
      db.courses.filter((c) => c.teacher_id === u.id).length +
      db.members.filter((m) => m.user_id === u.id).length,
    created_at: u.created_at,
  }
}

function adminPerson(userId: string) {
  const u = db.users.find((x) => x.id === userId)
  return { id: userId, account_id: u?.account_id ?? '', name: u?.name ?? '' }
}

/**
 * 事件列表的一列（規則同後端：老師自有 key 的花費只有老師本人看得到；
 * 不帶活動，活動只在詳細裡）
 */
function adminAiEvent({
  teacher_id,
  course_id,
  topic_id: _topicId,
  has_payload: _hasPayload,
  ...event
}: DbAiEvent) {
  const course = db.courses.find((c) => c.id === course_id)
  const ownKey = event.credential_source === 'teacher'
  return {
    ...event,
    cost_usd: ownKey ? null : event.cost_usd,
    teacher: adminPerson(teacher_id),
    course: course ? { id: course.id, name: course.name } : null,
  }
}

/** 假的原始輸入輸出：照 OpenRouter 的格式產生，內容跟活動、階段對得上 */
function mockAiPayload(event: DbAiEvent) {
  const topic = db.topics.find((t) => t.id === event.topic_id)
  // 不記錄是哪一段對話：假資料拿這個活動的第一段對話當作送出的內容
  const session = db.sessions.find((s) => s.topic_id === event.topic_id)
  const lastStudent = session?.messages.filter((m) => m.sender === 'student').slice(-1)[0]
  const reply =
    event.stage === 'dialogue'
      ? JSON.stringify({ reply: '你為什麼這樣認為？可以舉一個例子嗎？' })
      : JSON.stringify({ summary: `「${topic?.setup.topic ?? ''}」的整理結果` })
  const response =
    event.status === 'pending' || event.http_status === null
      ? null
      : event.http_status === 429
        ? JSON.stringify({ error: { code: 429, message: 'Rate limit exceeded' } })
        : JSON.stringify({
            id: `gen-mock-${event.id}`,
            model: event.model_id,
            provider: 'OpenAI',
            choices: [{ finish_reason: 'stop', message: { role: 'assistant', content: reply } }],
            // 老師自有 key 的花費只有老師本人看得到，原始回應也拿掉
            usage: {
              total_tokens: event.total_tokens,
              ...(event.credential_source === 'server' && { cost: event.cost_usd }),
            },
          })
  return {
    request_json: {
      model: event.model_id,
      max_tokens: 1200,
      response_format: { type: 'json_schema' },
      messages: [
        { role: 'system', content: `你是蘇格拉底式的提問者。活動：${topic?.setup.topic ?? ''}` },
        { role: 'user', content: lastStudent?.content ?? '請依照設定產生內容。' },
      ],
    },
    response_text: response,
  }
}

function adminCourseRow(c: DbCourse) {
  return {
    id: c.id,
    name: c.name,
    creator: adminPerson(c.teacher_id),
    instructors: [adminPerson(c.teacher_id)],
    student_count: db.members.filter((m) => m.course_id === c.id && m.role === 'student').length,
    topic_count: db.topics.filter((t) => t.course_id === c.id).length,
    created_at: c.created_at,
  }
}

function fail(status: number, detail: unknown) {
  return HttpResponse.json({ detail }, { status })
}

function validationError(field: string, msg: string) {
  return fail(422, [{ loc: ['body', field], msg, type: 'value_error' }])
}

const noContent = () => new HttpResponse(null, { status: 204 })

async function body<T>(request: Request): Promise<Partial<T>> {
  try {
    return (await request.json()) as Partial<T>
  } catch {
    return {}
  }
}

const now = () => new Date().toISOString()
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

function tokenFor(user: DbUser) {
  return `mock-token.${user.id}`
}

function userFromRequest(request: Request): DbUser | undefined {
  const header = request.headers.get('Authorization') ?? ''
  const id = header.replace(/^Bearer\s+mock-token\./, '')
  return db.users.find((u) => u.id === id)
}

const PASSWORD_CHANGE_EXEMPT = ['/users/me', '/auth/password', '/auth/logout']

/** 管理員 API 以外，管理員也能用的帳號 API */
const ADMIN_ALLOWED = [...PASSWORD_CHANGE_EXEMPT, '/users/me/preferences']

/** 檢查登入與全域角色；回傳錯誤 Response 或使用者 */
function authorize(request: Request, roles?: DbRole[]): DbUser | Response {
  const user = userFromRequest(request)
  if (!user) return fail(401, 'Not authenticated or token expired')
  const path = new URL(request.url).pathname
  if (user.must_change_password && !PASSWORD_CHANGE_EXEMPT.some((p) => path.endsWith(p))) {
    return fail(403, 'Password change required')
  }
  // 管理員不能用學生、老師的 API（同後端 require_non_admin）
  if (
    user.role === 'SUPERADMIN' &&
    !roles?.includes('SUPERADMIN') &&
    !ADMIN_ALLOWED.some((p) => path.endsWith(p))
  ) {
    return fail(403, 'Admin accounts cannot use student or teacher features')
  }
  if (roles && !roles.includes(user.role)) {
    if (roles.includes('SUPERADMIN')) return fail(403, 'Admin privileges required')
    if (roles.includes('TEACHER')) return fail(403, 'Teacher privileges required')
    return fail(403, 'Student privileges required')
  }
  return user
}

function route(
  group: ApiGroup | null,
  method: Method,
  path: string,
  resolver: (info: Info) => unknown,
) {
  return http[method](`${BASE}${path}`, async (info) => {
    const mode = group ? scenarios.groups[group] : 'normal'
    await delay(scenarios.latency)
    // 模擬系統更新中：所有 API（含 /health）都回 nginx 會回的 503 maintenance
    if (scenarios.maintenance) return fail(503, 'maintenance')
    if (mode === 'pending') await delay('infinite')
    if (mode === 'slow') await delay(3000)
    if (mode === 'error') return fail(500, 'Internal Server Error')
    const params = info.params as Info['params']
    const empty = mode === 'empty' && method === 'get'
    return (await resolver({ request: info.request, params, empty })) as Response
  })
}

function generatePassword() {
  return secureRandomString('abcdefghjkmnpqrstuvwxyz23456789', 10)
}

/** 後端的 role 是陣列（管理員只有 ["SUPERADMIN"]） */
function profile(user: DbUser) {
  return {
    account_id: user.account_id,
    name: user.name,
    role: [user.role],
    preferred_language: user.preferred_language,
    must_change_password: user.must_change_password,
  }
}

// ---------- 課程身分與權限 ----------

const userById = (id: string) => db.users.find((u) => u.id === id)

/** 這個學生是否在課程黑名單中 */
function isBlocked(courseId: string, userId: string) {
  return db.blacklist.some((b) => b.course_id === courseId && b.user_id === userId)
}

function membership(
  user: DbUser,
  course: DbCourse,
): { role: CourseRole; permissions: TaPermission[] } | null {
  if (course.teacher_id === user.id) return { role: 'teacher', permissions: [] }
  const m = db.members.find((x) => x.course_id === course.id && x.user_id === user.id)
  return m ? { role: m.role, permissions: m.role === 'ta' ? [...m.permissions] : [] } : null
}

const studentsOf = (courseId: string) =>
  db.members.filter((m) => m.course_id === courseId && m.role === 'student')

/** 老師，或有指定權限的助教 */
function canDo(
  access: { role: CourseRole; permissions: TaPermission[] },
  permission?: TaPermission,
) {
  if (access.role === 'teacher') return true
  return access.role === 'ta' && !!permission && access.permissions.includes(permission)
}

/** 找課程並確認是成員：回傳 [課程, 身分] 或錯誤 */
function courseFor(user: DbUser, courseId: string | undefined) {
  const course = db.courses.find((c) => c.id === courseId)
  const access = course && membership(user, course)
  if (!course || !access) return fail(404, 'Course not found')
  return [course, access] as const
}

function topicFor(user: DbUser, topicId: string | undefined) {
  const topic = db.topics.find((t) => t.id === topicId)
  if (!topic) return fail(404, 'Topic not found')
  const found = courseFor(user, topic.course_id)
  if (found instanceof Response) return fail(404, 'Topic not found')
  return [topic, found[0], found[1]] as const
}

const sessionsOf = (topicId: string) => db.sessions.filter((s) => s.topic_id === topicId)

/** 刪除課程和它的活動、對話、報告、總結、成員（老師刪課、管理員刪課、刪老師共用） */
function deleteCourseData(courseId: string) {
  const topicIds = db.topics.filter((t) => t.course_id === courseId).map((t) => t.id)
  const sessionIds = db.sessions.filter((s) => topicIds.includes(s.topic_id)).map((s) => s.id)
  db.reports = db.reports.filter((r) => !sessionIds.includes(r.session_id))
  db.sessions = db.sessions.filter((s) => !topicIds.includes(s.topic_id))
  db.summaries = db.summaries.filter((s) => !topicIds.includes(s.topic_id))
  db.topics = db.topics.filter((t) => t.course_id !== courseId)
  db.members = db.members.filter((m) => m.course_id !== courseId)
  db.blacklist = db.blacklist.filter((b) => b.course_id !== courseId)
  db.courses = db.courses.filter((c) => c.id !== courseId)
}
/** 對話 API 回傳的狀態是小寫的 outcome（open／completed／…），課程題目列表才用 IN_PROGRESS／COMPLETED */
const dialogueStatus = (session: DbSession) =>
  session.status !== 'COMPLETED'
    ? 'open'
    : session.ending_reason === 'turn_limit' ||
        session.ending_reason === 'student_requested_stop' ||
        session.ending_reason === 'teacher_ended_stage2'
      ? 'ended'
      : 'completed'

/** 有沒有達成過目標；種子資料沒有這個欄位，已結束的當作達成目標後結束 */
const goalOf = (session: DbSession) =>
  session.goal_reached ??
  (session.status === 'COMPLETED' && (session.ending_reason ?? 'goal_reached') === 'goal_reached')

/** 讀訊息、結束對話、串流 done 都會帶的欄位（後端 #267 的 lifecycle_fields） */
function lifecycle(session: DbSession) {
  const open = session.status !== 'COMPLETED'
  return {
    report_eligible: !open,
    ending_reason: open ? null : (session.ending_reason ?? 'goal_reached'),
    can_finish_early:
      open &&
      turnsOf(session) >= MIN_FINISH_TURNS &&
      !!session.milestones_ready &&
      !!session.core_ready,
  }
}
const reportOf = (sessionId: string) => db.reports.find((r) => r.session_id === sessionId)
const turnsOf = (session: DbSession) =>
  session.messages.filter((m) => m.sender === 'student').length

/** AI 費用由課程建立者的 key 支付；沒有 key 就跟後端一樣回 409，不會改用系統 key */
const hasTeacherKey = (course: DbCourse) =>
  Boolean(db.aiSettings.find((s) => s.user_id === course.teacher_id)?.api_keys.length)
/** 學生回答過才需要 AI；老師沒有 key 時報告和摘要會產生失敗 */
const lacksKeyFor = (topicId: string, sessions: DbSession[]) => {
  const topic = db.topics.find((t) => t.id === topicId)
  const course = db.courses.find((c) => c.id === topic?.course_id)
  return !!course && !hasTeacherKey(course) && sessions.some((s) => turnsOf(s) > 0)
}
const needTeacherKey = (course?: DbCourse) =>
  !course || hasTeacherKey(course) ? undefined : fail(409, 'Teacher API key is not configured')

function courseJson(course: DbCourse, access: { role: CourseRole; permissions: TaPermission[] }) {
  const canSeeCount = canDo(access, 'view_members')
  return {
    course_id: course.id,
    name: course.name,
    description: course.description,
    teacher_name: userById(course.teacher_id)?.name ?? '',
    topic_count: db.topics.filter(
      (t) => t.course_id === course.id && (access.role !== 'student' || t.status !== 'setup'),
    ).length,
    my_role: access.role,
    my_permissions: access.permissions,
    invite_code: course.invite_code,
    student_count: canSeeCount ? studentsOf(course.id).length : null,
  }
}

/**
 * 課程列表的 session_status 跟真後端一樣讀舊的 status 欄位：
 * 只有達成目標結束才是 COMPLETED；提早結束、回合用完、老師結束（outcome 是 ended）都還是 IN_PROGRESS
 */
function legacyStatus(session: DbSession) {
  return dialogueStatus(session) === 'completed' ? 'COMPLETED' : 'IN_PROGRESS'
}

function topicJson(topic: DbTopic, user: DbUser, role: CourseRole) {
  const base = {
    topic_id: topic.id,
    title: topic.setup.topic,
    description: topic.setup.core_question,
    topic_status: topic.status,
    age_band: topic.setup.age_band,
    max_turns: topic.setup.max_turns,
  }
  if (role === 'student') {
    const session = sessionsOf(topic.id).find((s) => s.student_id === user.id)
    return {
      ...base,
      session_status: session ? legacyStatus(session) : null,
      session_id: session?.id ?? null,
    }
  }
  const completed = sessionsOf(topic.id).filter((s) => s.status === 'COMPLETED').length
  return { ...base, answered_count: completed, student_count: studentsOf(topic.course_id).length }
}

function setupJson(topic: DbTopic) {
  return {
    topic_id: topic.id,
    course_id: topic.course_id,
    topic_status: topic.status,
    model_id: topic.model_id,
    setup: { ...topic.setup },
  }
}

const AGE_BANDS = ['13-15', '16-18', 'university_plus']
const MAX_TURNS = [5, 10, 15]

/** 檢查八欄：回傳錯誤 Response 或乾淨的 setup */
function checkSetup(raw: Partial<TopicSetup> | undefined, requireComplete: boolean) {
  if (!raw) return validationError('setup', 'Field required')
  if (!AGE_BANDS.includes(String(raw.age_band)))
    return validationError('age_band', 'Invalid age band')
  if (!MAX_TURNS.includes(Number(raw.max_turns)))
    return validationError('max_turns', 'Invalid max turns')
  const text = (key: keyof TopicSetup) => String(raw[key] ?? '').trim()
  if (requireComplete) {
    for (const key of [
      'topic',
      'core_question',
      'inquiry_focus',
      'background_info',
      'exclusions',
    ] as const) {
      if (!text(key)) return fail(422, { message: 'Setup is incomplete', missing: [key] })
    }
  }
  return {
    age_band: raw.age_band,
    max_turns: Number(raw.max_turns),
    topic: text('topic'),
    core_question: text('core_question'),
    inquiry_focus: text('inquiry_focus'),
    background_info: text('background_info'),
    exclusions: text('exclusions') || '未指定',
    opening_message: text('opening_message'),
  } as TopicSetup
}

function useAi(user: DbUser, stage: UsageStage, input: number, output: number) {
  const settings = aiSettingsOf(user)
  settings.usage[stage].request_count += 1
  settings.usage[stage].input_tokens += input
  settings.usage[stage].output_tokens += output
}

function aiSettingsOf(user: DbUser) {
  let settings = db.aiSettings.find((s) => s.user_id === user.id)
  if (!settings) {
    settings = {
      user_id: user.id,
      api_keys: [],
      default_model_id: db.models[0]!.model_id,
      usage: {
        setup: { request_count: 0, input_tokens: 0, output_tokens: 0 },
        dialogue: { request_count: 0, input_tokens: 0, output_tokens: 0 },
        report: { request_count: 0, input_tokens: 0, output_tokens: 0 },
        summary: { request_count: 0, input_tokens: 0, output_tokens: 0 },
      },
    }
    db.aiSettings.push(settings)
  }
  return settings
}

const MODEL_TEST_REASONS = [
  'invalid_key',
  'no_credit',
  'model_not_found',
  'unsupported_format',
  'rate_limited',
  'timeout',
  'provider_error',
] satisfies ModelTestReason[]

function modelRef(modelId: string) {
  // 建議清單以外的模型沒有名稱，跟後端一樣直接顯示 ID
  const model = db.models.find((m) => m.model_id === modelId)
  return { id: modelId, name: model?.name ?? modelId }
}

function apiKeysOf(settings: DbAiSettings) {
  return {
    configured: settings.api_keys.length > 0,
    api_keys: settings.api_keys.map(({ id, key, created_at }) => ({
      id,
      masked_key: `${key.slice(0, 3)}...${key.slice(-4)}`,
      created_at,
    })),
  }
}

// ---------- 摘要 ----------

const summariesOf = (topicId: string) =>
  db.summaries.filter((s) => s.topic_id === topicId).sort((a, b) => a.version - b.version)
const latestSummary = (topicId: string) => summariesOf(topicId).slice(-1)[0]
const publishedSummary = (topicId: string) =>
  summariesOf(topicId).find((s) => s.status === 'published')

/** 跟後端一樣：發布才算一版。還沒發布的草稿直接取代，發布過的版本不動、開始下一版 */
function storeSummary(next: Omit<DbSummary, 'version' | 'ever_published'>): DbSummary {
  const latest = latestSummary(next.topic_id)
  if (latest && !latest.ever_published)
    return Object.assign(latest, { ...next, version: latest.version })
  const added = { ...next, version: (latest?.version ?? 0) + 1, ever_published: false }
  db.summaries.push(added)
  return added
}

/** 老師改的文字；沒送的部分留著原本的。跟原本一樣就回傳 null */
function editedSummary(latest: DbSummary, data: SummaryText): DbSummary | null {
  const next = {
    ...latest,
    overview: data.overview,
    viewpoint_summary: data.viewpoint_summary,
    discussion_questions: data.discussion_questions ?? latest.discussion_questions,
    limitations: data.limitations ?? latest.limitations,
    groups: latest.groups.map((group, i) => ({
      ...group,
      reasons: data.group_reasons?.[i] ?? group.reasons,
    })),
  }
  return JSON.stringify(next) === JSON.stringify(latest) ? null : { ...next, updated_at: now() }
}

function summaryJson(s: DbSummary) {
  return {
    summary_id: `sum-${s.topic_id}-${s.version}`,
    version: s.version,
    summary_status: s.status,
    overview: s.overview,
    viewpoint_summary: s.viewpoint_summary,
    discussion_questions: s.discussion_questions ?? [],
    limitations: s.limitations ?? [],
    denominator: s.denominator,
    // 跟後端一樣不回傳群組 id（前端用順序當代號）
    groups: s.groups.map(({ group_id: _id, ...group }) => group),
    ungrouped_report_ids: s.ungrouped_report_ids,
    teacher_guidance: s.teacher_guidance ?? null,
    created_at: s.created_at,
    updated_at: s.updated_at,
  }
}

function teacherSummaryJson(topic: DbTopic, summary: DbSummary | undefined) {
  return {
    topic_status: topic.status,
    published_version: publishedSummary(topic.id)?.version ?? null,
    published_versions: summariesOf(topic.id)
      .filter((s) => s.ever_published)
      .map((s) => s.version)
      .reverse(),
    summary: summary ? summaryJson(summary) : null,
    preparation_status: preparationStatus(topic),
  }
}

/**
 * 背景整理全班摘要的進度（後端 #272）：時間到了就在第一次讀取時產生草稿。
 * 沒有可以整理的報告（例如沒有人回答過）就當作失敗，老師可以重試。
 */
function preparationStatus(topic: DbTopic): GenerationStatus | null {
  const prep = topic.preparation
  if (!prep) return null
  if (prep.failed) return 'failed'
  if (prep.done) return 'ready'
  const reports = sessionsOf(topic.id).map((s) => reportOf(s.id))
  if (prep.ready_at > Date.now() || reports.some((r) => r && !r.failed && r.ready_at > Date.now()))
    return 'processing'
  storeSummary(draftSummary(topic))
  prep.done = true
  const course = db.courses.find((c) => c.id === topic.course_id)
  const teacher = course && userById(course.teacher_id)
  if (teacher) useAi(teacher, 'summary', 2600, 700)
  return 'ready'
}

/** 開始在背景整理全班摘要；guidance 是老師跟 AI 討論後的分類意見（#307） */
function startPreparation(topic: DbTopic, guidance?: string) {
  topic.preparation = {
    ready_at: Date.now() + 3000,
    failed: lacksKeyFor(topic.id, sessionsOf(topic.id)),
    done: false,
    guidance,
  }
}

/**
 * 假的「跟 AI 討論分類」（#307）：照目前的群組回一段說明；
 * 老師的話裡有「合併、拆、分成、改成…」這類要調整的字，才給出可以直接送去重新分類的意見
 */
function discussionReply(summary: DbSummary, teacherText: string) {
  const groups = summary.groups.map((g) => `「${g.name}」（${g.count} 人）`).join('、')
  const wantsChange = /合併|拆|分成|改成|重新分|merge|split|regroup/i.test(teacherText)
  return {
    version: summary.version,
    reply: wantsChange
      ? `可以。目前分成 ${summary.groups.length} 組：${groups}。我會依照你的意見重新整理，確認沒問題就按「依此重新分類」。`
      : `目前分成 ${summary.groups.length} 組：${groups}。分組是依照每位同學最後的立場和理由。你覺得哪裡不合適？例如想合併或拆開哪幾組？`,
    regroup_instruction: wantsChange ? `依照老師的意見調整分組：${teacherText}` : null,
  }
}

/** 依報告的最終觀點分群，產生新的摘要草稿 */
function draftSummary(topic: DbTopic): Omit<DbSummary, 'version'> {
  const ready = sessionsOf(topic.id)
    .map((s) => reportOf(s.id))
    .filter((r) => r && !r.failed && r.ready_at <= Date.now())
    .map((r) => r!.report)
    // 沒有回答的學生不算參與者（後端 #272）
    .filter((r) => r.completed_turns > 0)
  const byView = new Map<string, string[]>()
  for (const report of ready) {
    const key = report.final_viewpoint ?? '未分類'
    byView.set(key, [...(byView.get(key) ?? []), report.report_id])
  }
  const total = ready.length
  const groups = [...byView.entries()].map(([name, ids], i) => ({
    group_id: `g-${topic.id}-${i + 1}`,
    name,
    conditions: `${ids.length} 位同學的最終立場是「${name}」`,
    count: ids.length,
    percentage: total ? Math.round((ids.length / total) * 100) : 0,
    report_ids: ids,
  }))
  const at = now()
  return {
    topic_id: topic.id,
    status: 'draft',
    overview: total
      ? `全班 ${total} 位同學完成探究，分成 ${groups.length} 種觀點。`
      : '沒有學生提交回答。',
    viewpoint_summary:
      groups.map((g) => `${g.name}（${g.count} 人）`).join('、') || '目前還沒有可以整理的報告。',
    denominator: total,
    groups,
    ungrouped_report_ids: [],
    teacher_guidance: topic.preparation?.guidance ?? null,
    created_at: at,
    updated_at: at,
  }
}

// ---------- 對話 ----------

/** 四項有效證據的最低回答數；仍須 milestones_ready 判定 */
const MIN_FINISH_TURNS = 3

// ---------- 查詢小幫手（#309） ----------
// 跟真後端一樣：查詢跟正式對話分開存，不算回合；每段對話最多 30 次，對話結束後不能再問
const MAX_LOOKUPS = 30
const lookupsBySession = new Map<string, LookupMessage[]>()

function lookupsOf(sessionId: string) {
  let list = lookupsBySession.get(sessionId)
  if (!list) {
    list = []
    lookupsBySession.set(sessionId, list)
  }
  return list
}

function lookupAsked(list: LookupMessage[]) {
  return list.filter((m) => m.sender === 'student').length
}

function lookupOpen(session: DbSession) {
  const topic = db.topics.find((t) => t.id === session.topic_id)
  return session.status !== 'COMPLETED' && topic?.status !== 'summary'
}

function mockLookupAnswer(quote: string | null) {
  const subject = quote ? `「${quote.length > 30 ? `${quote.slice(0, 30)}…` : quote}」` : '這個問題'
  return `（假資料）${subject}在這段對話裡的意思，真的後端會由 AI 用白話解釋，並舉一個生活中的例子。\n查詢小幫手只幫你看懂對話，不會告訴你該怎麼回答導魷。`
}

/**
 * 結束對話，並跟真後端（#267）一樣立刻開始產生個人報告。
 * reason：goal_reached 達成目標後選結束｜turn_limit 回合用完｜student_requested_stop 提早結束
 */
export function completeSession(
  session: DbSession,
  reason: NonNullable<DbSession['ending_reason']> = 'goal_reached',
) {
  session.status = 'COMPLETED'
  session.awaiting_end_consent = false
  session.ending_reason = reason
  if (reason === 'goal_reached') session.goal_reached = true
  session.completed_at = now()
  startSessionReport(session)
}

/**
 * 開始產生個人報告（POST /sessions/{id}/report，老師的重新產生也用這個）。
 * 跟真後端一樣：正在產生或已完成就沿用那一筆；還沒有報告或上次失敗才重新產生。
 */
export function startSessionReport(session: DbSession) {
  const existing = reportOf(session.id)
  if (existing) {
    if (existing.failed) {
      existing.failed = lacksKeyFor(session.topic_id, [session])
      existing.ready_at = Date.now() + 4000
    }
    return
  }
  const topic = db.topics.find((t) => t.id === session.topic_id)!
  const index = db.sessions.filter((s) => s.topic_id === topic.id).indexOf(session) + 1
  db.reports.push({
    session_id: session.id,
    // 報告要等 4 秒才「產生完成」，前端可以看到「產生中」的畫面
    ready_at: Date.now() + 4000,
    failed: lacksKeyFor(session.topic_id, [session]),
    report: withEnding(
      session,
      mockReport({
        sessionId: session.id,
        topic,
        messages: session.messages,
        anonymousId: `學生 ${String.fromCharCode(64 + Math.min(index, 26))}`,
        completedAt: session.completed_at ?? now(),
      }),
    ),
  })
}

/** 報告帶上結束原因；沒達成目標時照樣有報告，但證據標成部分不足並說明限制（負責人的決定） */
function withEnding(session: DbSession, report: PersonalReport): PersonalReport {
  const reason = session.ending_reason ?? 'goal_reached'
  // 種子資料沒有 goal_reached：當作達成目標後結束
  const goal = session.goal_reached ?? reason === 'goal_reached'
  // 一次都沒回答（老師結束對話時才會發生）：照樣產生報告，但只說明沒有證據（後端 #272）
  if (turnsOf(session) === 0)
    return {
      ...report,
      completed_turns: 0,
      completion_reason: reason,
      goal_reached: false,
      ended_at: session.completed_at,
      evidence_status: 'insufficient',
      viewpoint_status: null,
      final_viewpoint: null,
      viewpoint_summary: '學生尚未提交任何回答，沒有可供評估的對話證據。',
      limitations: '未提交學生回答；不計入全班摘要的參與者分母。',
      timeline: [],
    }
  return {
    ...report,
    completion_reason: reason,
    goal_reached: goal,
    ended_at: session.completed_at,
    ...(goal
      ? {}
      : {
          evidence_status: report.completed_turns <= 2 ? 'insufficient' : 'partial',
          limitations:
            reason === 'teacher_ended_stage2'
              ? '老師結束了對話，還沒有足夠的回應檢驗反方的挑戰，「修正或辯護」的判斷有限。'
              : reason === 'turn_limit'
                ? '回合用完時還沒有足夠的回應檢驗反方的挑戰，「修正或辯護」的判斷有限。'
                : '提早結束，還沒有足夠的回應檢驗反方的挑戰，「修正或辯護」的判斷有限。',
        }),
  }
}

/** 沒有報告（還沒人開始產生）時回 null */
function reportJson(sessionId: string) {
  const report = reportOf(sessionId)
  if (!report) return null
  if (report.failed) {
    const session = db.sessions.find((s) => s.id === sessionId)
    return {
      report_status: 'failed',
      report: null,
      teacher_key_missing: !!session && lacksKeyFor(session.topic_id, [session]),
    }
  }
  if (report.ready_at > Date.now()) return { report_status: 'processing', report: null }
  return { report_status: 'ready', report: report.report }
}

function conversationStatusJson(topic: DbTopic) {
  const sessions = sessionsOf(topic.id)
  const open = sessions.filter((s) => s.status !== 'COMPLETED').length
  const stage2Closed = topic.status === 'summary'
  return {
    topic_id: topic.id,
    topic_status: topic.status,
    open_dialogue_count: open,
    stage2_closed: stage2Closed,
    confirmation_required: !stage2Closed && open > 0,
    ended_dialogue_count: sessions.filter(
      (s) => s.status === 'COMPLETED' && s.ending_reason === 'teacher_ended_stage2',
    ).length,
    preparation_status: preparationStatus(topic),
  }
}

// ---------- 路由 ----------

export const handlers = [
  // ===== 健康檢查（前端在「系統更新中」時每 15 秒打一次）=====
  route(null, 'get', '/health', () =>
    HttpResponse.json({ status: 'ok', database: 'ok', redis: 'ok' }),
  ),

  // ===== 登入、註冊、帳號 =====
  route('auth', 'post', '/auth/register', async ({ request }) => {
    const data = await body<{ account_id: string; password: string; name: string }>(request)
    const account = (data.account_id ?? '').trim()
    if (!account) return validationError('account_id', 'Field required')
    if (!(data.name ?? '').trim()) return validationError('name', 'Field required')
    if ((data.password ?? '').length < 8)
      return validationError('password', 'String should have at least 8 characters')
    if (db.users.some((u) => u.account_id === account)) return fail(400, 'Account already exists')
    const user: DbUser = {
      id: newId('u'),
      account_id: account,
      name: (data.name ?? '').trim(),
      password: data.password ?? '',
      role: 'USER',
      must_change_password: false,
      preferred_language: 'zh-TW',
      created_at: now(),
    }
    db.users.push(user)
    return HttpResponse.json(
      { account_id: user.account_id, name: user.name, role: ['USER'], message: 'Registered' },
      { status: 201 },
    )
  }),

  route('auth', 'post', '/auth/login', async ({ request }) => {
    const data = await body<{ account_id: string; password: string }>(request)
    const user = db.users.find((u) => u.account_id === (data.account_id ?? '').trim())
    if (!user || user.password !== data.password) return fail(401, 'Invalid account or password')
    return HttpResponse.json(profile(user), {
      headers: { Authorization: `Bearer ${tokenFor(user)}` },
    })
  }),

  route('auth', 'post', '/auth/logout', () => HttpResponse.json({ ok: true })),

  route('auth', 'get', '/users/me', ({ request }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    return HttpResponse.json(profile(user))
  }),

  route('auth', 'put', '/auth/password', async ({ request }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const data = await body<{ old_password: string; new_password: string }>(request)
    if (data.old_password !== user.password) return fail(400, 'Old password is incorrect')
    if ((data.new_password ?? '').length < 8) {
      return validationError('new_password', 'String should have at least 8 characters')
    }
    user.password = data.new_password ?? DEMO_PASSWORD
    user.must_change_password = false
    return HttpResponse.json({ message: 'Password updated' })
  }),

  route('auth', 'patch', '/users/me/preferences', async ({ request }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const data = await body<{ preferred_language: string }>(request)
    const lang = data.preferred_language
    if (lang !== 'zh-TW' && lang !== 'en' && lang !== 'es') return fail(400, 'Invalid language')
    user.preferred_language = lang
    return HttpResponse.json({ preferred_language: lang, message: 'Preferences updated' })
  }),

  // ===== 管理員主控台（帳號、課程、AI 用量；改名＋重設密碼） =====
  route('adminConsole', 'get', '/admin/ai/teachers', ({ request, empty }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const url = new URL(request.url)
    const events = empty ? [] : aiEventsInRange(url)
    const ids = new Set([
      ...db.users.filter((u) => u.role === 'TEACHER').map((u) => u.id),
      ...events.map((e) => e.teacher_id),
    ])
    const rows = [...ids].map((id) => {
      const mine = events.filter((e) => e.teacher_id === id)
      const settings = db.aiSettings.find((s) => s.user_id === id)
      // 老師使用狀況只給總 tokens；依 key 分開的 tokens 是事件列表的統計
      const {
        teacher_tokens: _teacherTokens,
        server_tokens: _serverTokens,
        ...totals
      } = aiTotals(mine)
      return {
        teacher: adminPerson(id),
        api_key_configured: Boolean(settings?.api_keys.length),
        ...totals,
        last_used_at: mine.reduce<string | null>(
          (latest, e) => (latest === null || e.started_at > latest ? e.started_at : latest),
          null,
        ),
      }
    })
    return HttpResponse.json(rows)
  }),

  route('adminConsole', 'get', '/admin/ai/events', ({ request, empty }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const url = new URL(request.url)
    const teacherId = url.searchParams.get('teacher_id')
    const courseId = url.searchParams.get('course_id')
    const status = url.searchParams.get('status')
    const stage = url.searchParams.get('stage')
    if (status && !['success', 'failed'].includes(status)) return fail(422, 'Invalid status')
    const matching = (empty ? [] : aiEventsInRange(url))
      .filter((e) => !teacherId || e.teacher_id === teacherId)
      .filter((e) => !courseId || e.course_id === courseId)
      .filter((e) => !status || e.status === status)
      .filter((e) => !stage || e.stage === stage)
      .sort((x, y) => y.started_at.localeCompare(x.started_at))
    const page = paginate(matching, url)
    return HttpResponse.json({
      ...page,
      items: page.items.map(adminAiEvent),
      stats: eventStats(matching),
    })
  }),

  route('adminConsole', 'get', '/admin/ai/events/:eventId', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const event = db.aiEvents.find((e) => e.id === params.eventId)
    if (!event) return fail(404, 'AI event not found')
    const payload = event.has_payload ? mockAiPayload(event) : null
    const topic = db.topics.find((t) => t.id === event.topic_id)
    return HttpResponse.json({
      ...adminAiEvent(event),
      topic: topic ? { id: topic.id, title: topic.setup.topic } : null,
      request_json: payload?.request_json ?? null,
      response_text: payload?.response_text ?? null,
      response_truncated: false,
      payload_expired: payload === null,
      retention_days: 30,
    })
  }),

  route('adminConsole', 'get', '/admin/users', ({ request, empty }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const url = new URL(request.url)
    const role = url.searchParams.get('role') ?? 'USER'
    if (!['USER', 'TEACHER', 'ADMIN'].includes(role)) return validationError('role', 'Invalid')
    const q = (url.searchParams.get('q') ?? '').trim().toLowerCase()
    const matching = empty
      ? []
      : db.users
          .filter((u) => !q || `${u.account_id} ${u.name}`.toLowerCase().includes(q))
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
    const counts = { USER: 0, TEACHER: 0, ADMIN: 0 }
    for (const u of matching) counts[adminTab(u)] += 1
    const selected = matching.filter((u) => adminTab(u) === role)
    return HttpResponse.json({ ...paginate(selected.map(adminUserRow), url), counts })
  }),

  route('adminConsole', 'patch', '/admin/users/:userId', async ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const user = db.users.find((u) => u.id === params.userId)
    if (!user) return fail(404, 'User not found')
    if (user.role === 'SUPERADMIN') return fail(403, 'Cannot rename elevated admin account')
    const name = ((await body<{ name: string }>(request)).name ?? '').trim()
    if (!name || name.length > 128) return validationError('name', 'Invalid name')
    user.name = name
    return HttpResponse.json(adminUserRow(user))
  }),

  route('adminConsole', 'get', '/admin/users/:userId', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const user = db.users.find((u) => u.id === params.userId)
    if (!user) return fail(404, 'User not found')
    const taught = db.courses
      .filter((c) => c.teacher_id === user.id)
      .map((c) => ({
        course_id: c.id,
        course_name: c.name,
        course_role: 'TEACHER',
        joined_at: null,
        left_at: null,
      }))
    const joined = db.members
      .filter((m) => m.user_id === user.id)
      .map((m) => ({
        course_id: m.course_id,
        course_name: db.courses.find((c) => c.id === m.course_id)?.name ?? '',
        course_role: m.role.toUpperCase(),
        joined_at: m.joined_at,
        left_at: null,
      }))
    return HttpResponse.json({ ...adminUserRow(user), courses: [...taught, ...joined] })
  }),

  route('adminConsole', 'post', '/admin/users/:userId/reset-password', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const user = db.users.find((u) => u.id === params.userId)
    if (!user) return fail(404, 'User not found')
    if (user.role === 'SUPERADMIN') return fail(403, 'Cannot reset elevated admin account password')
    user.password = generatePassword()
    user.must_change_password = true
    return HttpResponse.json({ password: user.password, message: 'Password reset' })
  }),

  // 建立學生或老師（共用）：產生一次性初始密碼
  route('adminConsole', 'post', '/admin/users', async ({ request }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const data = await body<{ account_id: string; name: string; role: string }>(request)
    const account = (data.account_id ?? '').trim()
    const name = (data.name ?? '').trim()
    if (!account) return validationError('account_id', 'Field required')
    if (!name) return validationError('name', 'Field required')
    if (data.role !== 'USER' && data.role !== 'TEACHER') {
      return validationError('role', "Input should be 'USER' or 'TEACHER'")
    }
    if (db.users.some((u) => u.account_id === account)) return fail(400, 'Account already exists')
    const password = generatePassword()
    db.users.push({
      id: newId('u'),
      account_id: account,
      name,
      password,
      role: data.role,
      must_change_password: true,
      preferred_language: 'zh-TW',
      created_at: now(),
    })
    return HttpResponse.json({
      account_id: account,
      name,
      role: data.role,
      password,
      message: 'User created',
    })
  }),

  // 刪除學生或老師：學生的對話、報告、成員資格一起刪；老師建立的課程一起刪
  route('adminConsole', 'delete', '/admin/users/:userId', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const user = db.users.find((u) => u.id === params.userId)
    if (!user) return fail(404, 'User not found')
    if (user.role === 'SUPERADMIN') return fail(403, 'Cannot delete elevated admin account')
    for (const course of db.courses.filter((c) => c.teacher_id === user.id)) {
      deleteCourseData(course.id)
    }
    const sessionIds = db.sessions.filter((s) => s.student_id === user.id).map((s) => s.id)
    db.reports = db.reports.filter((r) => !sessionIds.includes(r.session_id))
    db.sessions = db.sessions.filter((s) => s.student_id !== user.id)
    db.members = db.members.filter((m) => m.user_id !== user.id)
    db.aiSettings = db.aiSettings.filter((a) => a.user_id !== user.id)
    db.users = db.users.filter((u) => u.id !== user.id)
    return noContent()
  }),

  route('adminConsole', 'get', '/admin/courses', ({ request, empty }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const url = new URL(request.url)
    const q = (url.searchParams.get('q') ?? '').trim().toLowerCase()
    const all = empty
      ? []
      : db.courses
          .filter((c) => !q || c.name.toLowerCase().includes(q))
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
    return HttpResponse.json(paginate(all.map(adminCourseRow), url))
  }),

  route('adminConsole', 'get', '/admin/courses/:courseId', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    const course = db.courses.find((c) => c.id === params.courseId)
    if (!course) return fail(404, 'Course not found')
    return HttpResponse.json({
      ...adminCourseRow(course),
      description: course.description,
      invitation_code: course.invite_code,
      members: db.members
        .filter((m) => m.course_id === course.id)
        .map((m) => ({
          user: adminPerson(m.user_id),
          role: m.role.toUpperCase(),
          joined_at: m.joined_at,
        })),
      topics: db.topics
        .filter((t) => t.course_id === course.id)
        .map((t) => ({
          id: t.id,
          title: t.setup.topic,
          stage: t.status,
          session_count: db.sessions.filter((s) => s.topic_id === t.id).length,
          created_at: t.created_at,
        })),
    })
  }),

  route('adminConsole', 'delete', '/admin/courses/:courseId', ({ request, params }) => {
    const admin = authorize(request, ['SUPERADMIN'])
    if (admin instanceof Response) return admin
    if (!db.courses.some((c) => c.id === params.courseId)) return fail(404, 'Course not found')
    deleteCourseData(String(params.courseId))
    return noContent()
  }),

  // 將學生或助教退出課程（假資料沒有記退出時間，直接拿掉成員資格）
  route(
    'adminConsole',
    'delete',
    '/admin/courses/:courseId/members/:userId',
    ({ request, params }) => {
      const admin = authorize(request, ['SUPERADMIN'])
      if (admin instanceof Response) return admin
      if (!db.courses.some((c) => c.id === params.courseId)) return fail(404, 'Course not found')
      const index = db.members.findIndex(
        (m) => m.course_id === params.courseId && m.user_id === params.userId,
      )
      if (index < 0) return fail(404, 'Member not found')
      db.members.splice(index, 1)
      return noContent()
    },
  ),

  // ===== 課程 =====
  route('courses', 'get', '/courses', ({ request, empty }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    if (empty) return HttpResponse.json([])
    const list = db.courses
      .map((c) => [c, membership(user, c)] as const)
      .filter(([, access]) => access)
      .map(([c, access]) => courseJson(c, access!))
    return HttpResponse.json(list)
  }),

  route('courses', 'post', '/courses', async ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const data = await body<{ name: string; description: string }>(request)
    const name = (data.name ?? '').trim()
    if (!name) return validationError('name', 'Field required')
    const course: DbCourse = {
      id: newId('c'),
      name,
      description: (data.description ?? '').trim(),
      invite_code: newInviteCode(),
      teacher_id: user.id,
      created_at: now(),
    }
    db.courses.push(course)
    return HttpResponse.json(
      { ...courseJson(course, { role: 'teacher', permissions: [] }), message: 'Course created' },
      { status: 201 },
    )
  }),

  // 黑名單（後端 PR #320）：老師查自己課程的黑名單，新到舊；帶 course_id 只列那門課。
  // 固定路徑要放在 /courses/:courseId 前面，不然 blacklist 會被當成課程 id。
  route('members', 'get', '/courses/blacklist', ({ request, empty }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const courseId = new URL(request.url).searchParams.get('course_id')
    const mine = db.courses.filter((c) => c.teacher_id === user.id)
    if (courseId && !mine.some((c) => c.id === courseId)) return fail(404, 'Course not found')
    const list = empty
      ? []
      : db.blacklist
          .filter((b) =>
            courseId ? b.course_id === courseId : mine.some((c) => c.id === b.course_id),
          )
          .sort((a, b) => b.blocked_at.localeCompare(a.blocked_at))
          .map((b) => {
            const u = userById(b.user_id)
            return {
              course_id: b.course_id,
              course_name: db.courses.find((c) => c.id === b.course_id)?.name ?? '',
              user_id: b.user_id,
              account_id: u?.account_id ?? '',
              name: u?.name ?? '',
              blocked_at: b.blocked_at,
              blocked_by: b.blocked_by,
            }
          })
    return HttpResponse.json(list)
  }),

  route('courses', 'get', '/courses/:courseId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    const { topic_count: _count, student_count: _students, ...json } = courseJson(course, access)
    return HttpResponse.json({
      ...json,
      ai_key_configured: access.role === 'student' ? null : hasTeacherKey(course),
    })
  }),

  route('courses', 'put', '/courses/:courseId', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    const data = await body<{ name: string; description: string }>(request)
    const name = (data.name ?? '').trim()
    if (!name) return validationError('name', 'Field required')
    course.name = name
    course.description = (data.description ?? '').trim()
    return HttpResponse.json({
      course_id: course.id,
      name: course.name,
      description: course.description,
      invite_code: course.invite_code,
      message: 'Course updated',
    })
  }),

  route('courses', 'delete', '/courses/:courseId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const course = db.courses.find((c) => c.id === params.courseId)
    if (!course) return noContent()
    if (course.teacher_id !== user.id) return fail(403, 'Not the course teacher')
    deleteCourseData(course.id)
    return noContent()
  }),

  route('courses', 'post', '/courses/join', async ({ request }) => {
    const user = authorize(request, ['USER'])
    if (user instanceof Response) return user
    const data = await body<{ invite_code: string }>(request)
    const code = (data.invite_code ?? '').trim().toUpperCase()
    if (!/^[A-Z2-9]{8}$/.test(code)) return validationError('invite_code', 'Invalid invite code')
    const course = db.courses.find((c) => c.invite_code === code)
    if (!course) return fail(404, 'Course not found')
    const access = membership(user, course)
    if (access?.role === 'student') return fail(400, 'Already enrolled in this course')
    if (access) return fail(400, 'Already a teacher or TA of this course')
    if (isBlocked(course.id, user.id)) return fail(400, 'Blacklisted from this course')
    db.members.push({
      course_id: course.id,
      user_id: user.id,
      role: 'student',
      permissions: [],
      joined_at: now(),
    })
    return HttpResponse.json(
      {
        course_id: course.id,
        name: course.name,
        invite_code: course.invite_code,
        my_role: 'student',
        message: 'Joined',
      },
      { status: 201 },
    )
  }),

  route('courses', 'delete', '/courses/:courseId/member', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const m = db.members.find((x) => x.course_id === params.courseId && x.user_id === user.id)
    if (m && m.role !== 'student') return fail(403, 'Teachers and TAs cannot leave this way')
    db.members = db.members.filter((x) => x !== m)
    return noContent()
  }),

  route('topics', 'get', '/courses/:courseId/topics', ({ request, params, empty }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    const topics = empty
      ? []
      : db.topics
          .filter(
            (t) => t.course_id === course.id && (access.role !== 'student' || t.status !== 'setup'),
          )
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
          .map((t) => topicJson(t, user, access.role))
    return HttpResponse.json({
      course_id: course.id,
      name: course.name,
      invite_code: course.invite_code,
      my_role: access.role,
      my_permissions: access.permissions,
      topics,
    })
  }),

  // ===== 課程名單、助教 =====
  route('members', 'get', '/courses/:courseId/members', ({ request, params, empty }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    const role = new URL(request.url).searchParams.get('role')
    if (role && role !== 'student' && role !== 'ta') return validationError('role', 'Invalid role')
    const allowed = role === 'student' ? canDo(access, 'view_members') : access.role === 'teacher'
    if (!allowed) return fail(403, 'Not allowed')
    const list = empty
      ? []
      : db.members
          .filter((m) => m.course_id === course.id && (!role || m.role === role))
          .map((m) => {
            const u = userById(m.user_id)
            return {
              user_id: m.user_id,
              account_id: u?.account_id ?? '',
              name: u?.name ?? '',
              role: m.role,
              joined_at: m.joined_at,
              permissions: m.role === 'ta' ? m.permissions : [],
            }
          })
    return HttpResponse.json(list)
  }),

  route('members', 'delete', '/courses/:courseId/students/:userId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    if (found[1].role !== 'teacher') return fail(403, 'Not the course teacher')
    db.members = db.members.filter(
      (m) =>
        !(m.course_id === params.courseId && m.user_id === params.userId && m.role === 'student'),
    )
    return noContent()
  }),

  // ===== 黑名單（後端 PR #320） =====
  route('members', 'post', '/courses/:courseId/blacklist', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    if (access.role !== 'teacher') return fail(403, 'Course teacher required')
    const data = await body<{ user_id: string }>(request)
    const target = userById(data.user_id ?? '')
    if (target?.role !== 'USER') return fail(404, 'Student not found')
    const m = db.members.find((x) => x.course_id === course.id && x.user_id === target.id)
    if (m?.role === 'ta') return fail(400, 'Only students can be blacklisted')
    // 還在課程裡就同時移出；已經在黑名單就不動（冪等）
    db.members = db.members.filter((x) => x !== m)
    if (!isBlocked(course.id, target.id))
      db.blacklist.push({
        course_id: course.id,
        user_id: target.id,
        blocked_at: now(),
        blocked_by: user.id,
      })
    return noContent()
  }),

  route('members', 'delete', '/courses/:courseId/blacklist/:userId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    if (found[1].role !== 'teacher') return fail(403, 'Course teacher required')
    db.blacklist = db.blacklist.filter(
      (b) => !(b.course_id === params.courseId && b.user_id === params.userId),
    )
    return noContent()
  }),

  route('members', 'post', '/courses/:courseId/tas', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    if (access.role !== 'teacher') return fail(403, 'Course teacher required')
    const data = await body<{
      account_id: string
      permissions?: TaPermission[] | null
      check?: boolean
    }>(request)
    const account = (data.account_id ?? '').trim()
    if (!account) return validationError('account_id', 'Field required')
    const target = db.users.find((u) => u.account_id === account)
    if (!target) return fail(404, 'Account not found')
    if (target.role === 'SUPERADMIN') return fail(400, 'Admins cannot be TAs')
    if (target.role !== 'USER') return fail(400, 'Teacher accounts cannot be TAs')
    const existing = db.members.find((m) => m.course_id === course.id && m.user_id === target.id)
    if (existing?.role === 'ta') return fail(400, 'Already a TA of this course')
    if (isBlocked(course.id, target.id))
      return fail(400, 'User is blacklisted; unblock before assigning as TA')
    const ALL: TaPermission[] = ['edit_topics', 'view_reports', 'edit_summary', 'view_members']
    // 沒給權限 = 四項全開（跟真後端一樣）
    const permissions = data.permissions ? ALL.filter((p) => data.permissions!.includes(p)) : ALL
    // check: true 只檢查、不寫入，回傳姓名給確認視窗
    if (data.check)
      return HttpResponse.json({
        user_id: target.id,
        account_id: target.account_id,
        name: target.name,
        permissions,
        message: 'TA can be assigned',
      })
    if (existing) {
      existing.role = 'ta'
      existing.permissions = permissions
    } else {
      db.members.push({
        course_id: course.id,
        user_id: target.id,
        role: 'ta',
        permissions,
        joined_at: now(),
      })
    }
    return HttpResponse.json(
      {
        user_id: target.id,
        account_id: target.account_id,
        name: target.name,
        permissions,
        message: 'TA added',
      },
      { status: 201 },
    )
  }),

  route('members', 'put', '/courses/:courseId/tas/:userId', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    if (found[1].role !== 'teacher') return fail(403, 'Not the course teacher')
    const ta = db.members.find(
      (m) => m.course_id === params.courseId && m.user_id === params.userId && m.role === 'ta',
    )
    if (!ta) return fail(404, 'TA not found')
    const data = await body<{ permissions: TaPermission[] }>(request)
    ta.permissions = data.permissions ?? []
    return HttpResponse.json({
      user_id: ta.user_id,
      permissions: ta.permissions,
      message: 'Permissions updated',
    })
  }),

  route('members', 'delete', '/courses/:courseId/tas/:userId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    if (found[1].role !== 'teacher') return fail(403, 'Not the course teacher')
    const index = db.members.findIndex(
      (m) => m.course_id === params.courseId && m.user_id === params.userId && m.role === 'ta',
    )
    if (index < 0) return fail(404, 'TA not found')
    db.members.splice(index, 1)
    return noContent()
  }),

  // ===== 題目：建立、設定、發布 =====
  route('topics', 'get', '/inquiry-models', ({ request }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    return HttpResponse.json(db.models)
  }),

  route('setup', 'post', '/courses/:courseId/topics', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = courseFor(user, params.courseId)
    if (found instanceof Response) return found
    const [course, access] = found
    if (!canDo(access, 'edit_topics')) return fail(403, 'Not allowed')
    const data = await body<{
      age_band: string
      max_turns: number
      course_description: string
      model_id: string
    }>(request)
    if (!AGE_BANDS.includes(String(data.age_band)))
      return validationError('age_band', 'Invalid age band')
    if (!MAX_TURNS.includes(Number(data.max_turns)))
      return validationError('max_turns', 'Invalid max turns')
    const description = (data.course_description ?? '').trim()
    if (!description) return validationError('course_description', 'Field required')
    if (description.length > 6000) return validationError('course_description', 'Too long')
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    await sleep(2500)
    const teacher = userById(course.teacher_id) ?? user
    const topic: DbTopic = {
      id: newId('t'),
      course_id: course.id,
      status: 'setup',
      course_description: description,
      model_id: data.model_id || aiSettingsOf(teacher).default_model_id,
      setup: mockSetup(description, data.age_band as never, Number(data.max_turns) as never),
      created_at: now(),
    }
    db.topics.push(topic)
    useAi(teacher, 'setup', 1800, 700)
    return HttpResponse.json(setupJson(topic), { status: 201 })
  }),

  route('topics', 'delete', '/topics/:topicId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    if (found[2].role !== 'teacher') return fail(403, 'Not the course teacher')
    const topicId = found[0].id
    const sessionIds = db.sessions.filter((s) => s.topic_id === topicId).map((s) => s.id)
    db.reports = db.reports.filter((r) => !sessionIds.includes(r.session_id))
    db.sessions = db.sessions.filter((s) => s.topic_id !== topicId)
    db.summaries = db.summaries.filter((s) => s.topic_id !== topicId)
    db.topics = db.topics.filter((t) => t.id !== topicId)
    return noContent()
  }),

  route('setup', 'get', '/topics/:topicId/setup', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    if (!canDo(found[2], 'edit_topics')) return fail(403, 'Not allowed')
    return HttpResponse.json(setupJson(found[0]))
  }),

  route('setup', 'put', '/topics/:topicId/setup', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (!canDo(access, 'edit_topics')) return fail(403, 'Not allowed')
    if (topic.status !== 'setup') return fail(400, 'Topic is not in setup')
    const data = await body<{ setup: TopicSetup }>(request)
    const setup = checkSetup(data.setup, false)
    if (setup instanceof Response) return setup
    topic.setup = setup
    return HttpResponse.json({ ...setupJson(topic), message: 'Setup saved' })
  }),

  route('setup', 'post', '/topics/:topicId/setup/refine', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, course, access] = found
    if (!canDo(access, 'edit_topics')) return fail(403, 'Not allowed')
    if (topic.status !== 'setup') return fail(400, 'Topic is not in setup')
    const data = await body<{ setup: TopicSetup; feedback: string }>(request)
    const feedback = (data.feedback ?? '').trim()
    if (!feedback) return validationError('feedback', 'Field required')
    const current = checkSetup(data.setup ?? topic.setup, false)
    if (current instanceof Response) return current
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    await sleep(2000)
    useAi(userById(course.teacher_id) ?? user, 'setup', 1500, 600)
    // 只回傳結果、不存檔
    return HttpResponse.json({ ...setupJson(topic), setup: mockRefine(current, feedback) })
  }),

  route('setup', 'post', '/topics/:topicId/setup/opening-message', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, course, access] = found
    if (!canDo(access, 'edit_topics')) return fail(403, 'Not allowed')
    if (topic.status !== 'setup') return fail(400, 'Topic is not in setup')
    const data = await body<{ setup: TopicSetup }>(request)
    const setup = checkSetup(data.setup, false)
    if (setup instanceof Response) return setup
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    await sleep(1200)
    useAi(userById(course.teacher_id) ?? user, 'setup', 600, 120)
    return HttpResponse.json({ opening_message: mockOpening(setup) })
  }),

  route('setup', 'post', '/topics/:topicId/publish', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, course, access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    if (topic.status !== 'setup') return fail(400, 'Topic is not in setup')
    const data = await body<{ setup: TopicSetup }>(request)
    const setup = checkSetup(data.setup, true)
    if (setup instanceof Response) return setup
    topic.setup = setup
    topic.status = 'conversation'
    return HttpResponse.json({ ...setupJson(topic), message: 'Topic published' })
  }),

  route('chat', 'get', '/topics/:topicId/explanation', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role === 'student' && topic.status === 'setup') return fail(404, 'Topic not found')
    return HttpResponse.json({
      topic_id: topic.id,
      title: topic.setup.topic,
      background: topic.setup.background_info,
      key_terms: [],
    })
  }),

  // ===== 對話 =====
  route('chat', 'post', '/topics/:topicId/sessions', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'student') return fail(403, 'Course membership required')
    if (topic.status === 'setup') return fail(404, 'Topic is still in setup')
    // 跟真後端一樣：已經有對話就直接回傳那一段（不會報錯）
    const existing = sessionsOf(topic.id).find((s) => s.student_id === user.id)
    if (existing)
      return HttpResponse.json({
        session_id: existing.id,
        topic_id: topic.id,
        session_status: dialogueStatus(existing),
      })
    if (topic.status === 'summary') return fail(400, 'Topic is in summary')
    const session: DbSession = {
      id: newId('ss'),
      topic_id: topic.id,
      student_id: user.id,
      status: 'IN_PROGRESS',
      awaiting_end_consent: false,
      messages: [
        {
          id: newId('m'),
          sender: 'ai',
          content: topic.setup.opening_message || mockOpening(topic.setup),
          created_at: now(),
        },
      ],
      completed_at: null,
    }
    db.sessions.push(session)
    return HttpResponse.json(
      { session_id: session.id, topic_id: topic.id, session_status: dialogueStatus(session) },
      { status: 201 },
    )
  }),

  route('chat', 'get', '/sessions/:sessionId/messages', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session) return fail(404, 'Session not found')
    if (session.student_id !== user.id) return fail(404, 'Session not found')
    const topic = db.topics.find((t) => t.id === session.topic_id)
    return HttpResponse.json({
      messages: session.messages.map((m) => ({
        message_id: m.id,
        sender: m.sender,
        content: m.content,
        created_at: m.created_at,
      })),
      session_status: dialogueStatus(session),
      max_turns: topic?.setup.max_turns ?? 5,
      completed_turns: turnsOf(session),
      goal_reached: goalOf(session),
      awaiting_end_consent: session.awaiting_end_consent,
      ...lifecycle(session),
    })
  }),

  route('chat', 'post', '/sessions/:sessionId/messages/stream', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session) return fail(404, 'Session not found')
    if (session.student_id !== user.id) return fail(404, 'Session not found')
    const topic = db.topics.find((t) => t.id === session.topic_id)
    if (!topic) return fail(404, 'Session not found')
    if (session.status === 'COMPLETED' || topic.status === 'summary')
      return fail(409, 'Dialogue is not accepting replies')
    const data = await body<{ content: string; request_id: string }>(request)
    const content = (data.content ?? '').trim()
    if (!content) return validationError('content', 'Field required')
    if (content.length > 6000) return validationError('content', 'Too long')
    const max = topic.setup.max_turns
    if (turnsOf(session) >= max) return fail(400, 'Turn cap reached')
    const noKey = needTeacherKey(db.courses.find((c) => c.id === topic.course_id))
    if (noKey) return noKey

    session.messages.push({ id: newId('m'), sender: 'student', content, created_at: now() })
    const turns = turnsOf(session)
    const isLast = turns >= max
    // 假的「AI 判斷達成目標」：第 3 次以後、回答有 15 個字以上就算達成（想測沒達成就一直短短回答）
    if (turns >= MIN_FINISH_TURNS && content.length >= 15) {
      session.goal_reached = true
      session.milestones_ready = true
      session.core_ready = true
    }
    // 跟真後端一樣：達成後每一回合都會再問一次；最後一回合直接結束，不問
    session.awaiting_end_consent =
      goalOf(session) && !!session.milestones_ready && !!session.core_ready && !isLast
    const reply = mockReply(content, turns, isLast)
    const messageId = newId('m')
    const teacher = userById(db.courses.find((c) => c.id === topic.course_id)?.teacher_id ?? '')

    const encoder = new TextEncoder()
    const speed = scenarios.typingSpeed
    const stream = new ReadableStream({
      async start(controller) {
        // 跟真後端一樣：先回報進行到哪個階段（畫面在「…」旁邊顯示），再邊生成邊送文字
        for (const stage of ['understanding', 'analyzing', 'planning']) {
          controller.enqueue(encoder.encode(`event: progress\ndata: {"stage":"${stage}"}\n\n`))
          await sleep(speed * 20)
        }
        for (let i = 0; i < reply.length; i += 2) {
          controller.enqueue(encoder.encode(`data: ${reply.slice(i, i + 2)}\n\n`))
          await sleep(speed * 2)
        }
        session.messages.push({ id: messageId, sender: 'ai', content: reply, created_at: now() })
        if (teacher) useAi(teacher, 'dialogue', 400, 120)
        // 回合用完：後端自動結束（ended、turn_limit）並開始產生報告
        if (isLast) completeSession(session, 'turn_limit')
        const done = {
          message_id: messageId,
          completed_turns: turns,
          is_completed: false,
          awaiting_end_consent: session.awaiting_end_consent,
          session_status: dialogueStatus(session),
          goal_reached: goalOf(session),
          ...lifecycle(session),
        }
        controller.enqueue(encoder.encode(`event: done\ndata: ${JSON.stringify(done)}\n\n`))
        controller.close()
      },
    })
    return new HttpResponse(stream, {
      headers: { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' },
    })
  }),

  route('chat', 'post', '/sessions/:sessionId/end', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session) return fail(404, 'Session not found')
    if (session.student_id !== user.id) return fail(404, 'Session not found')
    const data = await body<{ action: EndAction }>(request)
    if (session.status === 'COMPLETED') {
      // 跟真後端一樣：重複同一個結束動作回 200，其他動作回 409
      const same =
        (data.action === 'complete' && dialogueStatus(session) === 'completed') ||
        (data.action === 'finish' && dialogueStatus(session) === 'ended')
      if (!same) return fail(409, 'Dialogue has already ended')
      return HttpResponse.json({
        session_id: session.id,
        session_status: dialogueStatus(session),
        message: 'Dialogue has already ended',
        goal_reached: goalOf(session),
        ...lifecycle(session),
      })
    }
    if (
      (data.action === 'complete' || data.action === 'finish') &&
      !lifecycle(session).can_finish_early
    )
      return fail(
        409,
        session.milestones_ready
          ? 'Inquiry core question is not resolved'
          : 'Inquiry milestones are not met',
      )
    let message = 'Dialogue continues'
    if (data.action === 'complete') {
      if (!session.goal_reached) return fail(409, 'Inquiry goal is not met')
      completeSession(session, 'goal_reached')
      message = 'Dialogue completed'
    } else if (data.action === 'continue') {
      session.awaiting_end_consent = false
    } else if (data.action === 'finish') {
      completeSession(session, 'student_requested_stop')
      message = 'Dialogue ended early'
    } else if (data.action === 'abandon') {
      // 假後端放棄後直接刪掉，方便重新體驗（真後端會留著、狀態 abandoned，不能再回答）
      db.sessions = db.sessions.filter((s) => s !== session)
      return HttpResponse.json({
        session_id: session.id,
        session_status: 'abandoned',
        message: 'Dialogue abandoned',
      })
    } else {
      return validationError('action', 'Invalid action')
    }
    return HttpResponse.json({
      session_id: session.id,
      session_status: dialogueStatus(session),
      message,
      goal_reached: goalOf(session),
      ...lifecycle(session),
    })
  }),

  route('chat', 'get', '/sessions/:sessionId/lookups', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session || session.student_id !== user.id) return fail(404, 'Session not found')
    const list = lookupsOf(session.id)
    const remaining = Math.max(0, MAX_LOOKUPS - lookupAsked(list))
    return HttpResponse.json({
      messages: list,
      remaining,
      can_ask: lookupOpen(session) && remaining > 0,
    })
  }),

  route('chat', 'post', '/sessions/:sessionId/lookups', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session || session.student_id !== user.id) return fail(404, 'Session not found')
    const data = await body<{ content: string; quote: string | null; request_id: string }>(request)
    const content = (data.content ?? '').trim()
    if (!content) return validationError('content', 'Field required')
    if (content.length > 1000) return validationError('content', 'Too long')
    const quote = (data.quote ?? '').replace(/\s+/g, ' ').trim() || null
    if (quote && quote.length > 500) return validationError('quote', 'Too long')
    const list = lookupsOf(session.id)
    // 同一個 request_id 重送：直接回傳已經存好的回答
    const index = list.findIndex((m) => m.message_id === `q-${data.request_id}`)
    const saved = index >= 0 ? list[index + 1] : undefined
    if (index >= 0 && saved) {
      return HttpResponse.json({
        question: list[index],
        answer: saved,
        remaining: Math.max(0, MAX_LOOKUPS - lookupAsked(list)),
      })
    }
    if (!lookupOpen(session)) return fail(400, 'Dialogue is not accepting lookups')
    if (lookupAsked(list) >= MAX_LOOKUPS) return fail(400, 'Lookup limit reached')
    const topic = db.topics.find((t) => t.id === session.topic_id)
    const course = db.courses.find((c) => c.id === topic?.course_id)
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    // 真的模型通常要幾秒：等久一點，才看得到「小幫手正在查詢 · N 秒」的秒數在跑
    await sleep(scenarios.typingSpeed * 100)
    const question: LookupMessage = {
      message_id: `q-${data.request_id}`,
      sender: 'student',
      content,
      quote,
      created_at: now(),
    }
    const answer: LookupMessage = {
      message_id: newId('l'),
      sender: 'ai',
      content: mockLookupAnswer(quote),
      quote: null,
      created_at: now(),
    }
    list.push(question, answer)
    const teacher = userById(course?.teacher_id ?? '')
    if (teacher) useAi(teacher, 'dialogue', 300, 100)
    return HttpResponse.json({
      question,
      answer,
      remaining: Math.max(0, MAX_LOOKUPS - lookupAsked(list)),
    })
  }),

  // ===== 個人報告 =====
  // 錯誤碼照真後端：查無對話或不是本人 404、對話未完成 409、還沒開始產生報告 404
  route('reports', 'get', '/sessions/:sessionId/report', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session || session.student_id !== user.id) return fail(404, 'Session not found')
    if (session.status !== 'COMPLETED') return fail(409, 'Dialogue is not report-eligible')
    const json = reportJson(session.id)
    if (!json) return fail(404, 'Report not found')
    return HttpResponse.json(json)
  }),

  route('reports', 'post', '/sessions/:sessionId/report', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find((s) => s.id === params.sessionId)
    if (!session || session.student_id !== user.id) return fail(404, 'Session not found')
    if (session.status !== 'COMPLETED') return fail(409, 'Dialogue is not report-eligible')
    startSessionReport(session)
    return HttpResponse.json(reportJson(session.id))
  }),

  route('reports', 'get', '/topics/:topicId/reports', ({ request, params, empty }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, course, access] = found
    if (!canDo(access, 'view_reports')) return fail(403, 'Not allowed')
    const sessions = sessionsOf(topic.id).filter((s) => s.status === 'COMPLETED')
    // 學生還沒開始產生報告的對話不算在「產生中／失敗」裡（跟真後端一樣）
    const withReports = sessions.flatMap((session) => {
      const json = reportJson(session.id)
      return json ? [{ session, json }] : []
    })
    const statuses = withReports.map(({ json }) => json)
    // 格式照真後端：每一筆是 { report_status, report, student_display_name }，產生中、失敗的也會列出
    return HttpResponse.json({
      class_size: studentsOf(course.id).length,
      // 跟真後端一樣：completed_count 只算「達成目標後結束」，回合用完／提早結束算在 ended_count
      completed_count: sessions.filter((s) => dialogueStatus(s) === 'completed').length,
      ended_count: sessions.filter((s) => dialogueStatus(s) === 'ended').length,
      ready_count: statuses.filter((s) => s.report_status === 'ready').length,
      processing_count: statuses.filter(
        (s) => s.report_status === 'processing' || s.report_status === 'pending',
      ).length,
      failed_count: statuses.filter((s) => s.report_status === 'failed').length,
      reports: empty
        ? []
        : withReports.map(({ session, json }) => ({
            report_status: json.report_status,
            report: json.report,
            student_display_name: userById(session.student_id)?.name ?? '',
          })),
    })
  }),

  route('reports', 'post', '/topics/:topicId/reports/:sessionId', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const session = db.sessions.find(
      (s) => s.id === params.sessionId && s.topic_id === params.topicId,
    )
    if (!session) return fail(404, 'Session not found')
    if (session.status !== 'COMPLETED') return fail(409, 'Dialogue is not report-eligible')
    startSessionReport(session)
    return HttpResponse.json(reportJson(session.id))
  }),

  // ===== 全班摘要 =====
  route('summary', 'get', '/topics/:topicId/summary', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (!canDo(access, 'edit_summary') && !canDo(access, 'view_reports'))
      return fail(403, 'Not allowed')
    const raw = new URL(request.url).searchParams.get('version')
    // 先結算背景整理，剛整理好的草稿才會出現在這次的回應裡
    preparationStatus(topic)
    if (raw === null) return HttpResponse.json(teacherSummaryJson(topic, latestSummary(topic.id)))
    const version = Number(raw)
    if (!Number.isInteger(version) || version < 1)
      return validationError('version', 'Invalid version')
    const summary = summariesOf(topic.id).find((s) => s.version === version)
    if (!summary) return fail(404, 'Summary version not found')
    return HttpResponse.json(teacherSummaryJson(topic, summary))
  }),

  route('summary', 'post', '/topics/:topicId/summary', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (topic.status === 'setup') return fail(400, 'Topic is still in setup')
    if (topic.status === 'conversation')
      return fail(409, 'End the conversation before generating a summary')
    if (!canDo(access, 'edit_summary')) return fail(403, 'Not allowed')
    // body 可以不帶；帶 guidance 是依照 AI 討論的結果重新分類（#307）
    const { guidance } = await body<{ guidance: string }>(request)
    if (guidance != null && (typeof guidance !== 'string' || !guidance.trim()))
      return validationError('guidance', 'text is blank')
    // 跟後端 #272 一樣改成背景整理：先回 pending，前端再輪詢 GET /summary
    startPreparation(topic, guidance?.trim() || undefined)
    return HttpResponse.json(teacherSummaryJson(topic, undefined))
  }),

  route('summary', 'post', '/topics/:topicId/summary/discuss', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    const { messages } = await body<{ messages: { role: string; content: string }[] }>(request)
    const last = Array.isArray(messages) ? messages[messages.length - 1] : undefined
    if (!last || last.role !== 'teacher' || !String(last.content ?? '').trim())
      return validationError('messages', 'the last message must come from the teacher')
    if (topic.status !== 'summary') return fail(400, 'Class summary is not ready for discussion')
    if (!canDo(access, 'edit_summary')) return fail(403, 'Not allowed')
    const latest = latestSummary(topic.id)
    if (!latest) return fail(404, 'Summary not found')
    const course = db.courses.find((c) => c.id === topic.course_id)
    const noKey = needTeacherKey(course)
    if (noKey) return noKey
    const teacher = course && userById(course.teacher_id)
    if (teacher) useAi(teacher, 'summary', 1800, 300)
    // 模擬 AI 思考的時間（測試把 latency 設成 0 就不等）
    if (scenarios.latency) await delay(800)
    return HttpResponse.json(discussionReply(latest, String(last.content).trim()))
  }),

  // ===== 結束對話（老師，後端 #272）=====
  route('summary', 'get', '/topics/:topicId/conversation-status', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not allowed')
    return HttpResponse.json(conversationStatusJson(topic))
  }),

  route('summary', 'post', '/topics/:topicId/end-conversation', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not allowed')
    if (topic.status === 'setup') return fail(400, 'Topic is still in setup')
    const data = await body<{ confirm_open_dialogues?: boolean }>(request)
    const open = sessionsOf(topic.id).filter((s) => s.status !== 'COMPLETED')
    if (open.length && !data.confirm_open_dialogues)
      return HttpResponse.json(
        {
          detail: {
            code: 'open_dialogues_confirmation_required',
            open_dialogue_count: open.length,
            message: 'Open dialogues must be confirmed before ending the conversation',
          },
        },
        { status: 409 },
      )
    // 已經結束過：重新呼叫只重試失敗的整理
    const wasClosed = topic.status === 'summary'
    for (const session of open) completeSession(session, 'teacher_ended_stage2')
    topic.status = 'summary'
    if (!topic.preparation || topic.preparation.failed || !wasClosed) {
      for (const session of sessionsOf(topic.id)) startSessionReport(session)
      startPreparation(topic)
    }
    return HttpResponse.json(conversationStatusJson(topic))
  }),

  route('summary', 'patch', '/topics/:topicId/summary', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (!canDo(access, 'edit_summary')) return fail(403, 'Not allowed')
    const latest = latestSummary(topic.id)
    if (!latest) return fail(404, 'Summary not found')
    const data = await body<SummaryText>(request)
    const overview = (data.overview ?? '').trim()
    const viewpoint = (data.viewpoint_summary ?? '').trim()
    if (!overview) return validationError('overview', 'Field required')
    if (!viewpoint) return validationError('viewpoint_summary', 'Field required')
    const changed = editedSummary(latest, { ...data, overview, viewpoint_summary: viewpoint })
    const target = changed ? storeSummary(changed) : latest
    // 沒有改到內容時，發布中的版本不會變成草稿
    target.status = target === publishedSummary(topic.id) ? 'published' : 'draft'
    return HttpResponse.json({ summary: summaryJson(target) })
  }),

  route('summary', 'delete', '/topics/:topicId/summary/draft', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    if (['pending', 'processing'].includes(preparationStatus(topic) ?? ''))
      return fail(409, 'A new draft is being generated')
    if (!publishedSummary(topic.id)) return fail(409, 'No published summary')
    db.summaries = db.summaries.filter((s) => s.topic_id !== topic.id || s.ever_published)
    return HttpResponse.json(teacherSummaryJson(topic, latestSummary(topic.id)))
  }),

  route('summary', 'post', '/topics/:topicId/summary/review', async ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    const latest = latestSummary(topic.id)
    if (!latest) return fail(404, 'Summary not found')
    const data = await body<SummaryText>(request)
    const overview = (data.overview ?? '').trim()
    const viewpoint = (data.viewpoint_summary ?? '').trim()
    if (!overview || !viewpoint) return validationError('viewpoint_summary', 'Field required')
    const changed = editedSummary(latest, { ...data, overview, viewpoint_summary: viewpoint })
    const target = changed ? storeSummary(changed) : latest
    for (const s of summariesOf(topic.id)) {
      if (s !== target && s.status === 'reviewed') s.status = 'withdrawn'
    }
    target.status = 'reviewed'
    return HttpResponse.json({
      version: target.version,
      summary_status: 'reviewed',
      message: 'Reviewed',
    })
  }),

  route('summary', 'post', '/topics/:topicId/summary/publish', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    const latest = latestSummary(topic.id)
    if (!latest) return fail(404, 'Summary not found')
    if (latest.status !== 'reviewed') {
      return fail(400, {
        version: latest.version,
        summary_status: latest.status,
        message: 'Latest version is not reviewed',
      })
    }
    for (const s of summariesOf(topic.id)) {
      if (s.status === 'published') s.status = 'withdrawn'
    }
    latest.status = 'published'
    latest.ever_published = true
    return HttpResponse.json({
      version: latest.version,
      summary_status: 'published',
      message: 'Published',
    })
  }),

  route('summary', 'post', '/topics/:topicId/summary/withdraw', ({ request, params }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const [topic, , access] = found
    if (access.role !== 'teacher') return fail(403, 'Not the course teacher')
    const published = publishedSummary(topic.id)
    if (!published) return fail(404, 'No published summary')
    published.status = 'withdrawn'
    return HttpResponse.json({ summary_status: 'withdrawn', message: 'Withdrawn' })
  }),

  route('summary', 'get', '/topics/:topicId/summary/published', ({ request, params, empty }) => {
    const user = authorize(request)
    if (user instanceof Response) return user
    const found = topicFor(user, params.topicId)
    if (found instanceof Response) return found
    const published = publishedSummary(found[0].id)
    if (!published || empty) return HttpResponse.json({ summary: null })
    const grouped = published.groups.reduce((n, g) => n + g.count, 0)
    const ungrouped = Math.max(0, published.denominator - grouped)
    return HttpResponse.json({
      summary: {
        overview: published.overview,
        viewpoint_summary: published.viewpoint_summary,
        discussion_questions: published.discussion_questions ?? [],
        limitations: published.limitations ?? [],
        groups: published.groups.map(({ name, conditions, reasons, count, percentage }) => ({
          name,
          conditions,
          reasons: reasons ?? [],
          count,
          percentage,
        })),
        ungrouped_count: ungrouped,
        ungrouped_percentage: published.denominator
          ? Math.round((ungrouped / published.denominator) * 100)
          : 0,
        denominator: published.denominator,
      },
    })
  }),

  // ===== AI 金鑰與用量 =====
  route('ai', 'get', '/users/me/ai/usage', ({ request, empty }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const settings = aiSettingsOf(user)
    const model = db.models.find((m) => m.model_id === settings.default_model_id) ?? db.models[0]!
    const cost = (input: number, output: number) =>
      (input * model.input_price_usd + output * model.output_price_usd) / 1_000_000
    const stages = USAGE_STAGES.map(({ value }) => {
      const u = empty
        ? { request_count: 0, input_tokens: 0, output_tokens: 0 }
        : settings.usage[value]
      return {
        stage: value,
        request_count: u.request_count,
        total_tokens: u.input_tokens + u.output_tokens,
        input_tokens: u.input_tokens,
        output_tokens: u.output_tokens,
        cost_usd: u.request_count ? cost(u.input_tokens, u.output_tokens) : null,
      }
    })
    const input = stages.reduce((n, s) => n + s.input_tokens, 0)
    const output = stages.reduce((n, s) => n + s.output_tokens, 0)
    const requests = stages.reduce((n, s) => n + s.request_count, 0)
    return HttpResponse.json({
      month: now().slice(0, 7),
      total_tokens: input + output,
      input_tokens: input,
      output_tokens: output,
      request_count: requests,
      by_stage: stages,
      cost_usd: requests ? cost(input, output) : null,
      cost_source: requests ? 'estimate' : null,
      updated_at: requests ? now() : null,
    })
  }),

  route('ai', 'get', '/users/me/ai/settings', ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const settings = aiSettingsOf(user)
    return HttpResponse.json({
      ...apiKeysOf(settings),
      default_model: modelRef(settings.default_model_id),
    })
  }),

  route('ai', 'post', '/users/me/ai/api-keys', async ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const data = await body<{ api_key: string }>(request)
    const key = (data.api_key ?? '').trim()
    if (!/^sk-or-\S{8,}$/.test(key)) return validationError('api_key', 'Invalid API key format')
    const settings = aiSettingsOf(user)
    if (settings.api_keys.some((k) => k.key === key)) return fail(409, 'API key already added')
    if (settings.api_keys.length >= 10) return fail(409, 'API key limit reached')
    settings.api_keys.push({ id: crypto.randomUUID(), key, created_at: now() })
    return HttpResponse.json(apiKeysOf(settings), { status: 201 })
  }),

  route('ai', 'put', '/users/me/ai/api-keys/order', async ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const { key_ids = [] } = await body<{ key_ids: string[] }>(request)
    const settings = aiSettingsOf(user)
    const ordered = key_ids.flatMap((id) => settings.api_keys.find((k) => k.id === id) ?? [])
    if (new Set(ordered).size !== settings.api_keys.length || ordered.length !== key_ids.length)
      return fail(409, 'API keys changed')
    settings.api_keys = ordered
    return HttpResponse.json(apiKeysOf(settings))
  }),

  route('ai', 'delete', '/users/me/ai/api-keys/:keyId', ({ request, params }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const settings = aiSettingsOf(user)
    settings.api_keys = settings.api_keys.filter((k) => k.id !== params.keyId)
    return noContent()
  }),

  /** 假的模型測試：ID 含有失敗原因（例如 test/no_credit）就用那個原因失敗，其他都通過 */
  route('ai', 'post', '/users/me/ai/model/test', async ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const model_id = String((await body<{ model_id: string }>(request)).model_id ?? '').trim()
    if (!MODEL_ID_PATTERN.test(model_id) || model_id.length > MODEL_ID_MAX)
      return validationError('model_id', 'Invalid model id')
    const settings = aiSettingsOf(user)
    if (!settings.api_keys.length) return fail(409, 'Teacher API key is not configured')
    await sleep(1200)
    useAi(user, 'setup', 60, 20)
    const reason = MODEL_TEST_REASONS.find((r) => model_id.includes(r)) ?? null
    if (!reason) settings.tested_model_id = model_id
    const price = reason ? undefined : db.models.find((m) => m.model_id === model_id)
    return HttpResponse.json({
      ok: !reason,
      model_id,
      latency_ms: 1200,
      reason,
      input_price_usd: price?.input_price_usd ?? null,
      output_price_usd: price?.output_price_usd ?? null,
    })
  }),

  route('ai', 'get', '/users/me/ai/model/price', ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const { default_model_id: model_id } = aiSettingsOf(user)
    // 建議清單以外的模型在 mock 裡沒有價格
    const model = db.models.find((m) => m.model_id === model_id)
    return HttpResponse.json({
      model_id,
      input_price_usd: model?.input_price_usd ?? null,
      output_price_usd: model?.output_price_usd ?? null,
    })
  }),

  route('ai', 'patch', '/users/me/ai/model', async ({ request }) => {
    const user = authorize(request, ['TEACHER'])
    if (user instanceof Response) return user
    const data = await body<{ model_id: string }>(request)
    const settings = aiSettingsOf(user)
    if (!data.model_id || data.model_id !== settings.tested_model_id)
      return fail(422, 'Model has not passed the test')
    settings.default_model_id = data.model_id
    return HttpResponse.json({
      default_model: modelRef(data.model_id),
      message: 'Default model updated',
    })
  }),
]
