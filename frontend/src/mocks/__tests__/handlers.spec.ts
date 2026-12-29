import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { setupServer } from 'msw/node'
import { finishTopicForClass } from '../actions'
import { completeSession, handlers } from '../handlers'
import { db, resetDb } from '../db'
import { resetScenarios, scenarios } from '../scenarios'

const server = setupServer(...handlers)
const API = 'http://localhost:8000/api/v1'

beforeAll(() => server.listen({ onUnhandledRequest: 'error' }))
afterAll(() => server.close())
beforeEach(() => {
  resetDb()
  resetScenarios()
  scenarios.latency = 0
  scenarios.typingSpeed = 0
})
afterEach(() => server.resetHandlers())

async function call(path: string, init: RequestInit & { token?: string } = {}) {
  const headers = new Headers(init.headers)
  if (init.token) headers.set('Authorization', `Bearer ${init.token}`)
  if (init.body) headers.set('Content-Type', 'application/json')
  const res = await fetch(`${API}${path}`, { ...init, headers })
  const text = await res.text()
  return { res, data: text ? JSON.parse(text) : null }
}

async function login(account: string, password = 'password123') {
  const { res, data } = await call('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ account_id: account, password }),
  })
  return { res, data, token: (res.headers.get('Authorization') ?? '').replace('Bearer ', '') }
}

describe('假後端（v0.2）', () => {
  it('登入用 account_id，token 放在 Authorization header', async () => {
    const { res, data, token } = await login('wang')
    expect(res.status).toBe(200)
    expect(token).toMatch(/^mock-token\./)
    expect(data).toMatchObject({ account_id: 'wang', role: ['TEACHER'] })
  })

  it('管理員只有管理員身分，不能用學生、老師的 API', async () => {
    const { data, token } = await login('admin')
    expect(data.role).toEqual(['SUPERADMIN'])
    for (const path of ['/courses', '/users/me/ai/settings']) {
      expect((await call(path, { token })).res.status).toBe(403)
    }
    expect((await call('/users/me', { token })).res.status).toBe(200)
    expect((await call('/admin/users', { token })).res.status).toBe(200)
  })

  it('需要改密碼的老師，改完之前其他 API 會回 403', async () => {
    const { token } = await login('chen')
    const before = await call('/courses', { token })
    expect(before.res.status).toBe(403)
    const changed = await call('/auth/password', {
      method: 'PUT',
      token,
      body: JSON.stringify({ old_password: 'password123', new_password: 'newpassword1' }),
    })
    expect(changed.res.status).toBe(200)
    expect((await call('/courses', { token })).res.status).toBe(200)
  })

  it('課程列表依身分回傳 my_role；學生看不到學生人數', async () => {
    const teacher = await login('wang')
    const { data: courses } = await call('/courses', { token: teacher.token })
    expect(courses[0]).toMatchObject({ my_role: 'teacher', student_count: 10 })
    const ta = await login('s011')
    const { data: taCourses } = await call('/courses', { token: ta.token })
    expect(taCourses.find((c: { course_id: string }) => c.course_id === 'c-phil')).toMatchObject({
      my_role: 'ta',
      my_permissions: ['view_members', 'view_reports'],
    })
    const student = await login('s001')
    const { data: mine } = await call('/courses', { token: student.token })
    expect(mine[0].student_count).toBeNull()
  })

  it('學生看不到草稿（setup）的活動', async () => {
    const { token } = await login('s001')
    const { data } = await call('/courses/c-phil/topics', { token })
    expect(data.topics.map((t: { topic_status: string }) => t.topic_status)).not.toContain('setup')
    const teacher = await login('wang')
    const { data: all } = await call('/courses/c-phil/topics', { token: teacher.token })
    expect(all.topics.map((t: { topic_status: string }) => t.topic_status)).toContain('setup')
  })

  it('refine 帶畫面上的 setup，結果只回傳、不存檔；發布帶 setup 才存', async () => {
    const { token } = await login('wang')
    const { data: before } = await call('/topics/t-free/setup', { token })
    const edited = { ...before.setup, core_question: '畫面上改過、還沒存的問題' }
    const { data: refined } = await call('/topics/t-free/setup/refine', {
      method: 'POST',
      token,
      body: JSON.stringify({ setup: edited, feedback: '精簡一點' }),
    })
    expect(refined.setup.core_question).toBe('畫面上改過、還沒存的問題')
    const { data: saved } = await call('/topics/t-free/setup', { token })
    expect(saved.setup.core_question).toBe(before.setup.core_question)
    const { data: published } = await call('/topics/t-free/publish', {
      method: 'POST',
      token,
      body: JSON.stringify({ setup: edited }),
    })
    expect(published).toMatchObject({ topic_status: 'conversation' })
    expect(published.setup.core_question).toBe('畫面上改過、還沒存的問題')
  })

  it('情境：空資料、錯誤只影響指定的 API 群組', async () => {
    const { token } = await login('s001')
    scenarios.groups.courses = 'empty'
    expect((await call('/courses', { token })).data).toEqual([])
    scenarios.groups.courses = 'error'
    expect((await call('/courses', { token })).res.status).toBe(500)
    expect((await call('/users/me', { token })).res.status).toBe(200)
  })

  it('對話串流：逐段回傳文字，done 事件帶 completed_turns', async () => {
    const { token } = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    const res = await fetch(`${API}/sessions/${session.session_id}/messages/stream`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ content: '我覺得要看情況', request_id: 'r1' }),
    })
    expect(res.headers.get('Content-Type')).toContain('text/event-stream')
    const text = await res.text()
    expect(text).toContain('data: ')
    const done = JSON.parse(text.split('event: done\ndata: ')[1] ?? '{}')
    expect(done).toMatchObject({ completed_turns: 1, is_completed: false })
    const { data: history } = await call(`/sessions/${session.session_id}/messages`, { token })
    expect(history).toMatchObject({ completed_turns: 1, max_turns: 10 })
    expect(history.messages).toHaveLength(3)
  })

  it('個人報告：結束對話時自動開始產生；POST 沿用同一份、GET 輪詢', async () => {
    const { token } = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    const path = `/sessions/${session.session_id}/report`
    expect((await call(path, { token })).res.status).toBe(409)
    expect((await call(path, { method: 'POST', token })).data.detail).toBe(
      'Dialogue is not report-eligible',
    )

    completeSession(db.sessions.find((s) => s.id === session.session_id)!)
    expect((await call(path, { token })).data).toMatchObject({ report_status: 'processing' })
    const readyAt = db.reports.find((r) => r.session_id === session.session_id)!.ready_at
    await call(path, { method: 'POST', token })
    expect(db.reports.filter((r) => r.session_id === session.session_id)).toHaveLength(1)
    expect(db.reports.find((r) => r.session_id === session.session_id)!.ready_at).toBe(readyAt)

    const other = await login('s005')
    expect((await call(path, { token: other.token })).res.status).toBe(404)
  })

  it('結束規則：達成目標問學生、四項有證據後可以提早結束、回合用完自動結束', async () => {
    const { token } = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    const id = session.session_id
    const send = async (content: string) => {
      const res = await fetch(`${API}/sessions/${id}/messages/stream`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ content, request_id: crypto.randomUUID() }),
      })
      const text = await res.text()
      return JSON.parse(text.split('event: done\ndata: ')[1]!.split('\n')[0]!)
    }
    const end = (action: string) =>
      call(`/sessions/${id}/end`, { method: 'POST', token, body: JSON.stringify({ action }) })

    await send('短')
    expect((await end('finish')).data.detail).toBe('Inquiry milestones are not met')
    expect((await end('complete')).data.detail).toBe('Inquiry milestones are not met')
    await send('短')
    const third = await send('我覺得要看情況，因為說謊可能會破壞彼此的信任')
    expect(third).toMatchObject({
      session_status: 'open',
      awaiting_end_consent: true,
      goal_reached: true,
      can_finish_early: true,
    })
    expect((await end('continue')).data).toMatchObject({ session_status: 'open' })
    const { data: history } = await call(`/sessions/${id}/messages`, { token })
    expect(history).toMatchObject({ awaiting_end_consent: false, goal_reached: true })

    const max = db.topics.find((t) => t.id === 't-ai')!.setup.max_turns
    let last = third
    for (let turn = 4; turn <= max; turn += 1) last = await send('短')
    expect(last).toMatchObject({
      session_status: 'ended',
      ending_reason: 'turn_limit',
      report_eligible: true,
      awaiting_end_consent: false,
      is_completed: false,
    })
    expect((await end('continue')).data.detail).toBe('Dialogue has already ended')
    const { data: report } = await call(`/sessions/${id}/report`, { token })
    expect(report.report_status).toBe('processing')
  })

  it('四項已達成且歷史目標為真，核心仍有缺口時拒絕提早結束', async () => {
    const { token } = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    const current = db.sessions.find((s) => s.id === session.session_id)!
    for (let i = 0; i < 3; i += 1) {
      current.messages.push({ id: `core-${i}`, sender: 'student', content: '回答', created_at: '' })
    }
    current.milestones_ready = true
    current.core_ready = false
    current.goal_reached = true
    const history = await call(`/sessions/${current.id}/messages`, { token })
    expect(history.data.can_finish_early).toBe(false)
    for (const action of ['finish', 'complete']) {
      const result = await call(`/sessions/${current.id}/end`, {
        method: 'POST',
        token,
        body: JSON.stringify({ action }),
      })
      expect(result.res.status).toBe(409)
      expect(result.data.detail).toBe('Inquiry core question is not resolved')
    }
  })

  it('四項有證據後才可提早結束；未確認目標的報告仍誠實標示部分不足', async () => {
    const { token } = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    const dbSession = db.sessions.find((s) => s.id === session.session_id)!
    for (let i = 0; i < 3; i += 1) {
      dbSession.messages.push({ id: `x${i}`, sender: 'student', content: '短', created_at: '' })
    }
    dbSession.milestones_ready = true
    dbSession.core_ready = true
    const { data } = await call(`/sessions/${session.session_id}/end`, {
      method: 'POST',
      token,
      body: JSON.stringify({ action: 'finish' }),
    })
    expect(data).toMatchObject({
      session_status: 'ended',
      ending_reason: 'student_requested_stop',
      goal_reached: false,
      report_eligible: true,
    })
    const report = db.reports.find((r) => r.session_id === session.session_id)!.report
    expect(report).toMatchObject({
      completion_reason: 'student_requested_stop',
      goal_reached: false,
      evidence_status: 'partial',
    })
    expect(report.limitations).toBeTruthy()
  })

  it('老師結束對話（#272）：要確認進行中的對話；沒回答的學生也有報告但不算進分母', async () => {
    const student = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', {
      method: 'POST',
      token: student.token,
    })
    const { token } = await login('wang')
    const status = await call('/topics/t-ai/conversation-status', { token })
    expect(status.data).toMatchObject({ topic_status: 'conversation', confirmation_required: true })
    expect(status.data.open_dialogue_count).toBeGreaterThan(0)
    expect((await call('/topics/t-ai/summary', { method: 'POST', token })).res.status).toBe(409)

    const unconfirmed = await call('/topics/t-ai/end-conversation', {
      method: 'POST',
      token,
      body: JSON.stringify({}),
    })
    expect(unconfirmed.res.status).toBe(409)
    expect(unconfirmed.data.detail.code).toBe('open_dialogues_confirmation_required')

    const ended = await call('/topics/t-ai/end-conversation', {
      method: 'POST',
      token,
      body: JSON.stringify({ confirm_open_dialogues: true }),
    })
    expect(ended.data).toMatchObject({
      topic_status: 'summary',
      stage2_closed: true,
      open_dialogue_count: 0,
      preparation_status: 'processing',
    })
    expect((await call('/topics/t-ai/summary', { token })).data).toMatchObject({
      summary: null,
      preparation_status: 'processing',
    })

    // 時間快轉：報告和摘要都整理好
    for (const r of db.reports) r.ready_at = 0
    db.topics.find((t) => t.id === 't-ai')!.preparation!.ready_at = 0
    const summary = await call('/topics/t-ai/summary', { token })
    expect(summary.data.preparation_status).toBe('ready')
    const report = await call(`/sessions/${session.session_id}/report`, { token: student.token })
    expect(report.data.report).toMatchObject({
      completed_turns: 0,
      evidence_status: 'insufficient',
      completion_reason: 'teacher_ended_stage2',
      timeline: [],
    })
    const reportIds = summary.data.summary.groups.flatMap(
      (g: { report_ids: string[] }) => g.report_ids,
    )
    expect(reportIds).not.toContain(report.data.report.report_id)
  })

  it('摘要：審閱帶文字、只發布最新的已審閱版本；學生看得到發布版', async () => {
    const { token } = await login('wang')
    const { data: latest } = await call('/topics/t-lie/summary', { token })
    expect(latest).toMatchObject({
      published_version: 1,
      published_versions: [1],
      summary: { version: 2, summary_status: 'draft' },
    })
    const blocked = await call('/topics/t-lie/summary/publish', { method: 'POST', token })
    expect(blocked.res.status).toBe(400)
    const text = { overview: '新的總覽', viewpoint_summary: latest.summary.viewpoint_summary }
    const { data: reviewed } = await call('/topics/t-lie/summary/review', {
      method: 'POST',
      token,
      body: JSON.stringify(text),
    })
    expect(reviewed).toMatchObject({ version: 2, summary_status: 'reviewed' })
    const { data: published } = await call('/topics/t-lie/summary/publish', {
      method: 'POST',
      token,
    })
    expect(published).toMatchObject({ version: 2, summary_status: 'published' })
    const student = await login('s001')
    const { data: pub } = await call('/topics/t-lie/summary/published', { token: student.token })
    expect(pub.summary.overview).toBe('新的總覽')
    // 沒有改到內容：還是已發布
    const { data: unchanged } = await call('/topics/t-lie/summary', {
      method: 'PATCH',
      token,
      body: JSON.stringify(text),
    })
    expect(unchanged.summary).toMatchObject({ version: 2, summary_status: 'published' })
    // 發布過的版本不會被改：再修改就是下一版的草稿
    const { data: edited } = await call('/topics/t-lie/summary', {
      method: 'PATCH',
      token,
      body: JSON.stringify({ ...text, overview: '發布後的修改' }),
    })
    expect(edited.summary).toMatchObject({ version: 3, summary_status: 'draft' })
    expect((await call('/topics/t-lie/summary?version=2', { token })).data).toMatchObject({
      published_versions: [2, 1],
      summary: { overview: '新的總覽' },
    })
    // 捨棄草稿：回到發布的版本
    const discarded = await call('/topics/t-lie/summary/draft', { method: 'DELETE', token })
    expect(discarded.data).toMatchObject({
      published_version: 2,
      published_versions: [2, 1],
      summary: { version: 2, overview: '新的總覽', summary_status: 'published' },
    })
  })

  it('摘要：跟 AI 討論分類不存檔；帶討論結果重新整理會取代草稿（#307）', async () => {
    const { token } = await login('wang')
    const { data: before } = await call('/topics/t-lie/summary', { token })
    const version = before.summary.version
    const question = { role: 'teacher', content: '為什麼這樣分？' }
    const asked = await call('/topics/t-lie/summary/discuss', {
      method: 'POST',
      token,
      body: JSON.stringify({ messages: [question] }),
    })
    expect(asked.res.status).toBe(200)
    expect(asked.data).toMatchObject({ version, regroup_instruction: null })

    const agreed = await call('/topics/t-lie/summary/discuss', {
      method: 'POST',
      token,
      body: JSON.stringify({
        messages: [
          question,
          { role: 'assistant', content: asked.data.reply },
          { role: 'teacher', content: '請把前兩組合併' },
        ],
      }),
    })
    expect(agreed.data.regroup_instruction).toContain('請把前兩組合併')
    // 討論不會存成新版本
    expect((await call('/topics/t-lie/summary', { token })).data.summary.version).toBe(version)

    const wrongTurn = await call('/topics/t-lie/summary/discuss', {
      method: 'POST',
      token,
      body: JSON.stringify({ messages: [{ role: 'assistant', content: '你好' }] }),
    })
    expect(wrongTurn.res.status).toBe(422)

    const started = await call('/topics/t-lie/summary', {
      method: 'POST',
      token,
      body: JSON.stringify({ guidance: agreed.data.regroup_instruction }),
    })
    expect(started.data).toMatchObject({ summary: null, preparation_status: 'processing' })
    db.topics.find((t) => t.id === 't-lie')!.preparation!.ready_at = 0
    const { data: after } = await call('/topics/t-lie/summary', { token })
    expect(after.summary).toMatchObject({
      version,
      teacher_guidance: agreed.data.regroup_instruction,
    })
  })

  it('對話 API 回小寫狀態（open／completed）；再進入同一題沿用同一段對話', async () => {
    const { token } = await login('s004')
    const { data: created } = await call('/topics/t-ai/sessions', { method: 'POST', token })
    expect(created.session_status).toBe('open')
    const again = await call('/topics/t-ai/sessions', { method: 'POST', token })
    expect(again.data).toMatchObject({ session_id: created.session_id, session_status: 'open' })
    completeSession(db.sessions.find((s) => s.id === created.session_id)!)
    const { data: history } = await call(`/sessions/${created.session_id}/messages`, { token })
    expect(history.session_status).toBe('completed')
    const reply = await call(`/sessions/${created.session_id}/messages/stream`, {
      method: 'POST',
      token,
      body: JSON.stringify({ content: '再說一句', request_id: 'r2' }),
    })
    expect(reply.res.status).toBe(409)
    expect(reply.data.detail).toBe('Dialogue is not accepting replies')
  })

  it('全班報告：每一筆是 { report_status, report, student_display_name }', async () => {
    finishTopicForClass('t-ai')
    const { token } = await login('wang')
    const { data } = await call('/topics/t-ai/reports', { token })
    expect(data).not.toHaveProperty('groups')
    expect(data.reports.length).toBeGreaterThan(0)
    expect(Object.keys(data.reports[0]).sort()).toEqual([
      'report',
      'report_status',
      'student_display_name',
    ])
  })

  it('指派助教：check: true 只回傳姓名、不寫入；不能指派的帳號回錯誤', async () => {
    const { token } = await login('wang')
    const before = db.members.filter((m) => m.course_id === 'c-phil' && m.role === 'ta').length
    const checked = await call('/courses/c-phil/tas', {
      method: 'POST',
      token,
      body: JSON.stringify({ account_id: 's001', check: true }),
    })
    expect(checked.res.status).toBe(200)
    expect(checked.data).toMatchObject({ account_id: 's001', message: 'TA can be assigned' })
    expect(checked.data.name).toBeTruthy()
    expect(db.members.filter((m) => m.course_id === 'c-phil' && m.role === 'ta')).toHaveLength(
      before,
    )
    const teacher = await call('/courses/c-phil/tas', {
      method: 'POST',
      token,
      body: JSON.stringify({ account_id: 'chen', check: true }),
    })
    expect(teacher.data.detail).toBe('Teacher accounts cannot be TAs')
    const already = await call('/courses/c-phil/tas', {
      method: 'POST',
      token,
      body: JSON.stringify({ account_id: 's011', check: true }),
    })
    expect(already.data.detail).toBe('Already a TA of this course')
  })

  it('黑名單（#306）：被封鎖的學生不能用代碼加入、不能當助教；解除後可以再用代碼加入', async () => {
    const { token } = await login('wang')
    const post = (path: string, data: object) =>
      call(path, { method: 'POST', token, body: JSON.stringify(data) })

    // 初始資料：s013 在哲學概論的黑名單
    const list = await call('/courses/blacklist?course_id=c-phil', { token })
    expect(list.data).toEqual([expect.objectContaining({ account_id: 's013', name: '謝宜蓁' })])
    const blocked = await login('s013')
    const join = await call('/courses/join', {
      method: 'POST',
      token: blocked.token,
      body: JSON.stringify({ invite_code: 'PHSP3456' }),
    })
    expect(join.data.detail).toBe('Blacklisted from this course')

    // 移除時勾「同時加入黑名單」：移出課程＋加入黑名單；之後不能指派成助教
    const s001 = db.users.find((u) => u.account_id === 's001')!
    expect((await post('/courses/c-phil/blacklist', { user_id: s001.id })).res.status).toBe(204)
    expect(db.members.some((m) => m.course_id === 'c-phil' && m.user_id === s001.id)).toBe(false)
    const ta = await post('/courses/c-phil/tas', { account_id: 's001', check: true })
    expect(ta.data.detail).toBe('User is blacklisted; unblock before assigning as TA')
    const taOnly = await post('/courses/c-phil/blacklist', { user_id: 'u-s11' })
    expect(taOnly.data.detail).toBe('Only students can be blacklisted')

    // 列表新到舊；不帶 course_id 列老師所有課程的；不是自己的課 404；學生查 403
    const ordered = await call('/courses/blacklist?course_id=c-phil', { token })
    expect(ordered.data.map((b: { account_id: string }) => b.account_id)).toEqual(['s001', 's013'])
    expect((await call('/courses/blacklist', { token })).data).toHaveLength(2)
    expect((await call('/courses/blacklist?course_id=c-nope', { token })).res.status).toBe(404)
    expect((await call('/courses/blacklist', { token: blocked.token })).res.status).toBe(403)

    // 解除黑名單：不會自動回到課程，之後可以再用代碼加入
    const lift = await call('/courses/c-phil/blacklist/u-s13', { method: 'DELETE', token })
    expect(lift.res.status).toBe(204)
    expect(db.blacklist.some((b) => b.user_id === 'u-s13')).toBe(false)
    expect((await call('/courses/c-phil', { token: blocked.token })).res.status).toBe(404)
    const rejoin = await call('/courses/join', {
      method: 'POST',
      token: blocked.token,
      body: JSON.stringify({ invite_code: 'PHSP3456' }),
    })
    expect(rejoin.res.status).toBe(201)
  })

  it('老師沒有 key 也能結束對話：報告和摘要失敗，設定 key 後可以重新產生', async () => {
    const student = await login('s004')
    const { data: session } = await call('/topics/t-ai/sessions', {
      method: 'POST',
      token: student.token,
    })
    db.sessions
      .find((s) => s.id === session.session_id)!
      .messages.push({ id: 'x', sender: 'student', content: '要看情況', created_at: '' })
    const { token } = await login('wang')
    const teacher = db.users.find((u) => u.account_id === 'wang')!
    const settings = db.aiSettings.find((s) => s.user_id === teacher.id)!
    const keys = settings.api_keys
    settings.api_keys = []
    const end = () =>
      call('/topics/t-ai/end-conversation', {
        method: 'POST',
        token,
        body: JSON.stringify({ confirm_open_dialogues: true }),
      })
    const report = () => call(`/sessions/${session.session_id}/report`, { token: student.token })

    expect((await end()).data).toMatchObject({
      topic_status: 'summary',
      preparation_status: 'failed',
    })
    expect((await report()).data).toEqual({
      report_status: 'failed',
      report: null,
      teacher_key_missing: true,
    })

    settings.api_keys = keys
    expect((await end()).data.preparation_status).toBe('processing')
    expect((await report()).data.report_status).toBe('processing')
  })

  it('課程列表跟真後端一樣回傳舊的 status：老師結束對話後還是 IN_PROGRESS', async () => {
    const student = await login('s004')
    await call('/topics/t-ai/sessions', { method: 'POST', token: student.token })
    const { token } = await login('wang')
    await call('/topics/t-ai/end-conversation', {
      method: 'POST',
      token,
      body: JSON.stringify({ confirm_open_dialogues: true }),
    })
    const { data } = await call('/courses/c-phil/topics', { token: student.token })
    const topic = data.topics.find((t: { topic_id: string }) => t.topic_id === 't-ai')
    expect(topic).toMatchObject({ topic_status: 'summary', session_status: 'IN_PROGRESS' })
    expect(topic.session_id).toBeTruthy()
  })

  it('Debug「讓全班完成」：每位學生都有完成的對話', async () => {
    finishTopicForClass('t-ai')
    const { token } = await login('wang')
    const { data } = await call('/courses/c-phil/topics', { token })
    const topic = data.topics.find((t: { topic_id: string }) => t.topic_id === 't-ai')
    expect(topic).toMatchObject({ answered_count: 10, student_count: 10 })
  })

  it('模擬系統更新中：所有 API（含 /health）回 503 maintenance，關掉後恢復', async () => {
    expect((await call('/health')).data).toMatchObject({ status: 'ok' })
    scenarios.maintenance = true
    const down = await call('/health')
    expect(down.res.status).toBe(503)
    expect(down.data).toEqual({ detail: 'maintenance' })
    expect((await call('/courses')).res.status).toBe(503)
    scenarios.maintenance = false
    expect((await call('/health')).res.status).toBe(200)
  })
})

describe('假後端：管理員主控台', () => {
  it('帳號列表分成學生／老師／管理員，回傳各分頁人數；非管理員回 403', async () => {
    const { token } = await login('admin')
    const students = await call('/admin/users', { token })
    expect(students.res.status).toBe(200)
    const ids = students.data.items.map((u: { account_id: string }) => u.account_id)
    expect(ids).not.toContain('admin')
    expect(students.data.counts.ADMIN).toBe(1)
    expect(students.data.total).toBe(students.data.counts.USER)

    const admins = await call('/admin/users?role=ADMIN', { token })
    expect(admins.data.items.map((u: { account_id: string }) => u.account_id)).toEqual(['admin'])

    const teachers = await call('/admin/users?role=TEACHER', { token })
    expect(teachers.data.items.every((u: { role: string }) => u.role === 'TEACHER')).toBe(true)

    const paged = await call('/admin/users?page=2&page_size=5', { token })
    expect(paged.data).toMatchObject({ page: 2, page_size: 5 })
    expect(paged.data.items).toHaveLength(5)

    const found = await call('/admin/users?q=s001', { token })
    expect(found.data.items.map((u: { account_id: string }) => u.account_id)).toEqual(['s001'])
    expect(found.data.counts).toEqual({ USER: 1, TEACHER: 0, ADMIN: 0 })

    const teacher = await login('wang')
    expect((await call('/admin/users', { token: teacher.token })).res.status).toBe(403)
  })

  it('可以改學生姓名；空白回 422；管理員不能改', async () => {
    const { token } = await login('admin')
    const student = db.users.find((u) => u.account_id === 's001')!
    const renamed = await call(`/admin/users/${student.id}`, {
      method: 'PATCH',
      token,
      body: JSON.stringify({ name: ' 新名字 ' }),
    })
    expect(renamed.res.status).toBe(200)
    expect(student.name).toBe('新名字')
    const blank = await call(`/admin/users/${student.id}`, {
      method: 'PATCH',
      token,
      body: JSON.stringify({ name: '  ' }),
    })
    expect(blank.res.status).toBe(422)
    const self = await call('/admin/users/u-admin', {
      method: 'PATCH',
      token,
      body: JSON.stringify({ name: 'x' }),
    })
    expect(self.res.status).toBe(403)
  })

  it('重設學生密碼後，舊密碼不能登入、要改密碼；管理員本身不能重設', async () => {
    const { token } = await login('admin')
    const student = db.users.find((u) => u.account_id === 's001')!
    const reset = await call(`/admin/users/${student.id}/reset-password`, {
      method: 'POST',
      token,
    })
    expect(reset.res.status).toBe(200)
    expect((await login('s001')).res.status).toBe(401)
    expect(student.must_change_password).toBe(true)

    const self = await call('/admin/users/u-admin/reset-password', { method: 'POST', token })
    expect(self.res.status).toBe(403)
  })

  it('AI 老師使用狀況：每位老師一列，包含沒設定 API、沒有用量的老師', async () => {
    const { token } = await login('admin')
    const { res, data } = await call('/admin/ai/teachers', { token })
    expect(res.status).toBe(200)
    type Row = { teacher: { account_id: string }; api_key_configured: boolean }
    const byAccount = Object.fromEntries(data.map((r: Row) => [r.teacher.account_id, r]))
    expect(Object.keys(byAccount).sort()).toEqual(['chen', 'lin', 'wang'])
    expect(byAccount.wang.api_key_configured).toBe(true)
    expect(byAccount.chen).toMatchObject({
      api_key_configured: false,
      request_count: 0,
      failure_rate: null,
      last_used_at: null,
    })
    // 林老師只用系統 key；老師自有 key 的花費不給管理員看
    expect(byAccount.lin.server_cost_usd).toBeGreaterThan(0)
    expect(byAccount.lin.total_tokens).toBeGreaterThan(0)
    expect(byAccount.wang).not.toHaveProperty('teacher_cost_usd')
    // 日期範圍外沒有用量，但老師還是列出來
    const { data: future } = await call('/admin/ai/teachers?start=2030-01-01', { token })
    expect(future).toHaveLength(3)
    expect(future.every((r: { request_count: number }) => r.request_count === 0)).toBe(true)
  })

  it('AI 事件：列表不帶活動和對話，詳細才顯示活動和原始內容', async () => {
    const { token } = await login('admin')
    const { data: all } = await call('/admin/ai/events?page_size=100', { token })
    expect(
      all.items.every(
        (e: object) => !('topic' in e) && !('session_id' in e) && !('has_payload' in e),
      ),
    ).toBe(true)

    const linked = db.aiEvents.find((e) => e.topic_id && e.has_payload)!
    const { res, data: detail } = await call(`/admin/ai/events/${linked.id}`, { token })
    expect(res.status).toBe(200)
    expect(detail.topic.title).toBeTruthy()
    expect(detail).not.toHaveProperty('session_id')
    expect(detail.payload_expired).toBe(false)
    expect(detail.request_json.messages.length).toBeGreaterThan(0)
    const expired = db.aiEvents.find((e) => !e.has_payload)!
    const { data: old } = await call(`/admin/ai/events/${expired.id}`, { token })
    expect(old).toMatchObject({ payload_expired: true, request_json: null, response_text: null })
    // 老師自有 key 的原始回應有 tokens，但不含花費
    const ownKey = db.aiEvents.find((e) => e.credential_source === 'teacher' && e.has_payload)!
    const { data: own } = await call(`/admin/ai/events/${ownKey.id}`, { token })
    expect(own.response_text ?? '').toContain('total_tokens')
    expect(own.response_text ?? '').not.toContain('cost')
    expect((await call('/admin/ai/events/nope', { token })).res.status).toBe(404)
  })

  it('AI 事件列表：新的在前、可篩選，統計跟著篩選', async () => {
    const { token } = await login('admin')
    const { res, data } = await call('/admin/ai/events?page_size=5', { token })
    expect(res.status).toBe(200)
    expect(data.items).toHaveLength(5)
    expect(data.total).toBe(data.stats.request_count)
    const times = data.items.map((e: { started_at: string }) => e.started_at)
    expect(times).toEqual([...times].sort().reverse())
    expect(data.items[0].status).toBe('pending')
    expect(data.items[0].teacher.account_id).toBeTruthy()

    const { data: failed } = await call('/admin/ai/events?status=failed', { token })
    expect(failed.items.length).toBeGreaterThan(0)
    expect(failed.items.every((e: { status: string }) => e.status === 'failed')).toBe(true)
    expect(failed.stats.failure_rate).toBe(1)

    const { data: lin } = await call('/admin/ai/events?teacher_id=u-lin&stage=report', { token })
    expect(
      lin.items.every(
        (e: { teacher: { id: string }; stage: string }) =>
          e.teacher.id === 'u-lin' && e.stage === 'report',
      ),
    ).toBe(true)
    expect(lin.stats).not.toHaveProperty('teacher_cost_usd')
    // tokens 依 key 分開：林老師只用系統 key
    expect(lin.stats).not.toHaveProperty('total_tokens')
    expect(lin.stats.teacher_tokens).toBe(0)
    expect(lin.stats.server_tokens).toBeGreaterThan(0)

    const { data: all } = await call('/admin/ai/events?page_size=100', { token })
    // 老師自有 key 的呼叫：tokens 照常給，成本不給管理員看
    type Usage = { credential_source: string; total_tokens: number | null; cost_usd: number | null }
    const ownKey = all.items.filter((e: Usage) => e.credential_source === 'teacher')
    expect(ownKey.length).toBeGreaterThan(0)
    expect(ownKey.every((e: Usage) => e.cost_usd === null)).toBe(true)
    expect(ownKey.some((e: Usage) => e.total_tokens !== null)).toBe(true)
    const courseId = all.items.find((e: { course: { id: string } | null }) => e.course)!.course.id
    const { data: inCourse } = await call(`/admin/ai/events?course_id=${courseId}`, { token })
    expect(inCourse.total).toBeGreaterThan(0)
    expect(
      inCourse.items.every((e: { course: { id: string } | null }) => e.course?.id === courseId),
    ).toBe(true)

    const { res: bad } = await call('/admin/ai/events?status=pending', { token })
    expect(bad.status).toBe(422)
  })

  it('課程詳情包含成員與活動', async () => {
    const { token } = await login('admin')
    const { data } = await call('/admin/courses/c-phil', { token })
    expect(data.members.length).toBeGreaterThan(0)
    expect(data.topics.length).toBeGreaterThan(0)
    expect(data.creator.account_id).toBe('wang')
  })
})

describe('假後端：老師的 key 與模型', () => {
  const json = (method: string, data: unknown, token: string) => ({
    method,
    token,
    body: JSON.stringify(data),
  })

  it('模型要先測試通過才能儲存；ID 含失敗原因就會失敗', async () => {
    const { token } = await login('wang')
    const test = (model_id: string) =>
      call('/users/me/ai/model/test', json('POST', { model_id }, token))
    const save = (model_id: string) =>
      call('/users/me/ai/model', json('PATCH', { model_id }, token))
    expect((await save('a/new')).res.status).toBe(422)
    expect((await test('a/no_credit')).data).toMatchObject({ ok: false, reason: 'no_credit' })
    expect((await save('a/no_credit')).res.status).toBe(422)
    expect((await test('a/new')).data.ok).toBe(true)
    expect((await save('a/new')).data.default_model).toEqual({ id: 'a/new', name: 'a/new' })
    // 建議清單以外的模型在 mock 裡沒有價格
    expect((await call('/users/me/ai/model/price', { token })).data).toEqual({
      model_id: 'a/new',
      input_price_usd: null,
      output_price_usd: null,
    })
  })

  it('管理員不能測試模型', async () => {
    const { token } = await login('admin')
    const tested = await call('/users/me/ai/model/test', json('POST', { model_id: 'a/new' }, token))
    expect(tested.res.status).toBe(403)
  })

  it('課程建立者沒有 key 時不能新增活動，課程資料也會標示', async () => {
    const { token } = await login('lin')
    const { data: course } = await call('/courses/c-ethic', { token })
    expect(course.ai_key_configured).toBe(false)
    const created = await call(
      '/courses/c-ethic/topics',
      json('POST', { age_band: '16-18', max_turns: 10, course_description: '描述' }, token),
    )
    expect(created.res.status).toBe(409)
    expect(created.data.detail).toBe('Teacher API key is not configured')
  })
})
