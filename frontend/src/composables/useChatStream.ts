import { ref } from 'vue'
import { fetchEventSource } from '@microsoft/fetch-event-source'
import { API_BASE_URL, apiClient } from '@/api/client'
import { isMaintenanceResponse, reportMaintenance } from '@/api/serviceStatus'
import type { DialogueStatus, LifecycleFields } from '@/api/sessions'

/** done 事件（docs/API功能規格.md v0.2「發送回答並串流接收 AI 回覆」） */
export interface StreamDone extends LifecycleFields {
  message_id: string
  completed_turns: number
  /** 只有 completed 才是 true；回合用完（ended）是 false，要看 session_status／report_eligible */
  is_completed: boolean
  /** AI 判斷達成目標了，等學生選「結束」或「繼續」 */
  awaiting_end_consent: boolean
  /** 這一回合結束後的對話狀態：回合用完時是 ended（舊後端沒有這個欄位） */
  session_status?: DialogueStatus
  goal_reached?: boolean
}

/**
 * 回覆進行到哪個階段（progress 事件），在「…」旁邊顯示給學生看：
 *   understanding 正在理解你的回答 → analyzing 正在分析 → planning 正在想下一個問題
 * 階段只會往前走，也可能跳過（例如回答沒有理由就直接 planning，離題就直接出文字）。
 */
export type ReplyStage = 'understanding' | 'analyzing' | 'planning'
const REPLY_STAGES: readonly string[] = ['understanding', 'analyzing', 'planning']

export interface StreamHandlers {
  onChunk: (chunk: string) => void
  onDone?: (done: StreamDone) => void
  onProgress?: (stage: ReplyStage) => void
}

/** 串流失敗時丟出的錯誤，格式模仿 axios，這樣 getApiErrorMessage 也能用 */
export class StreamError extends Error {
  isAxiosError = true
  response?: { status: number; data: unknown }
  constructor(status: number, data: unknown) {
    super(`Stream failed with status ${status}`)
    this.response = { status, data }
  }
}

/**
 * 串流途中斷線：回覆還沒傳完（沒收到 done）連線就結束了。
 * 沒有 response，getApiErrorMessage 會當成網路問題；呼叫端會再讀一次歷史訊息確認有沒有存到。
 */
export class StreamClosedError extends Error {
  isAxiosError = true
  constructor() {
    super('Stream closed before the done event')
    this.name = 'StreamClosedError'
  }
}

/** error 事件的內容：串流開始後才失敗（模型失敗、生成中對話被改動…），後端沒有存這一回合 */
interface StreamErrorEvent {
  status?: number
  detail?: unknown
}

/** 串流閒置上限：送出後或收到上一則事件後，超過這段時間都沒有新內容就中止（150 秒） */
export const STREAM_IDLE_TIMEOUT_MS = 150_000

/** 串流閒置逾時丟出的錯誤，getApiErrorMessage 會轉成「導魷想太久了」的提示 */
export class StreamTimeoutError extends Error {
  constructor() {
    super(`Stream idle for ${STREAM_IDLE_TIMEOUT_MS} ms`)
    this.name = 'StreamTimeoutError'
  }
}

/**
 * 蘇格拉底對話串流（SSE）。
 * 對應 API: POST /sessions/{sessionId}/messages/stream，送 { content, request_id }
 *
 * 瀏覽器原生的 EventSource 只支援 GET、也不能帶 Authorization header，
 * 這個 API 是 POST + 需要帶 token，所以用 @microsoft/fetch-event-source。
 *
 * 事件格式（送出後馬上開始，後端邊分析邊回報、邊生成邊送）：
 *   event: progress / data: {"stage": …}  ← 目前進行到哪個階段（ReplyStage），還沒有文字時顯示
 *   data: 文字片段                         ← 一般訊息，依序接起來就是整段回覆
 *   event: done / data: {…}               ← 最後一個，回覆已存好，帶 StreamDone（已用回合數、是否結束、是否詢問結束）
 *   event: error / data: {…}              ← 串流開始後才失敗（{ status, detail }，例如模型失敗 502、
 *                                           超過上下文 413），這一回合沒有存；當成請求失敗丟出 StreamError，
 *                                           呼叫端會拿掉這則回覆、讓學生重送
 * 不用呼叫模型就能判斷的錯誤（找不到對話、回合用完、另一則回覆還在跑…）還是一般的 JSON 錯誤，在 onopen 處理。
 * 沒收到 done 或 error 連線就結束（例如伺服器重啟）→ 丟出 StreamClosedError。
 *
 * request_id：同一則回答重試時要沿用同一個，後端才不會重複扣回合。
 *
 * 登入續期：這個請求不是走 axios，client.ts 的自動續期管不到。
 * access token 過期時後端回 401（還沒開始串流），這裡先打一次 GET /users/me 讓 axios 換新 token，
 * 再用同一個 request_id 重送一次；續期也失敗就照 axios 的流程登出（GET /users/me 的 401 會處理）。
 *
 * 閒置逾時：送出請求後開始計時，每收到一則事件就重新計時；超過 STREAM_IDLE_TIMEOUT_MS 沒有新事件，
 * 就中止請求並丟出 StreamTimeoutError（不能靜靜返回，否則畫面會一直停在「思考中」）。
 */
export function useChatStream() {
  const isStreaming = ref(false)

  async function streamMessage(
    sessionId: string,
    content: string,
    requestId: string,
    handlers: StreamHandlers,
  ) {
    isStreaming.value = true
    try {
      try {
        await openStream(sessionId, content, requestId, handlers)
      } catch (err) {
        if (!(err instanceof StreamError) || err.response?.status !== 401) throw err
        // token 過期：續期成功才重送，失敗就丟出原本的錯誤
        await apiClient.get('/users/me').catch(() => Promise.reject(err))
        await openStream(sessionId, content, requestId, handlers)
      }
    } finally {
      isStreaming.value = false
    }
  }

  return { isStreaming, streamMessage }
}

async function openStream(
  sessionId: string,
  content: string,
  requestId: string,
  handlers: StreamHandlers,
) {
  const token = localStorage.getItem('access_token')
  const controller = new AbortController()
  let timedOut = false
  let idleTimer: ReturnType<typeof setTimeout> | undefined
  // 每次收到事件都重新計時；逾時就標記後中止，由下面的流程丟出 StreamTimeoutError
  const resetIdleTimer = () => {
    clearTimeout(idleTimer)
    idleTimer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, STREAM_IDLE_TIMEOUT_MS)
  }
  const clearIdleTimer = () => clearTimeout(idleTimer)
  let finished = false

  try {
    resetIdleTimer()
    await fetchEventSource(
      `${API_BASE_URL}/sessions/${encodeURIComponent(sessionId)}/messages/stream`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: token ? `Bearer ${token}` : '',
        },
        body: JSON.stringify({ content, request_id: requestId }),
        // 跟 axios 一樣帶 cookie（refresh cookie）
        credentials: 'include',
        signal: controller.signal,
        openWhenHidden: true,
        async onopen(response) {
          if (response.ok) return
          const data = await response.json().catch(() => ({}))
          if (isMaintenanceResponse(response.status, data)) reportMaintenance()
          throw new StreamError(response.status, data)
        },
        onmessage(event) {
          resetIdleTimer()
          if (event.event === 'done') {
            finished = true
            clearIdleTimer()
            handlers.onDone?.(JSON.parse(event.data) as StreamDone)
            controller.abort()
            return
          }
          if (event.event === 'error') {
            finished = true
            clearIdleTimer()
            const data = parseErrorEvent(event.data)
            // 在這裡丟出會經過 onerror，fetchEventSource 停止並把錯誤交給呼叫端
            throw new StreamError(data.status ?? 500, { detail: data.detail })
          }
          if (event.event === 'progress') {
            const stage = parseStage(event.data)
            if (stage) handlers.onProgress?.(stage)
            return
          }
          // 不認得的具名事件先忽略，不要當成回覆文字
          if (event.event && event.event !== 'message') return
          handlers.onChunk(event.data)
        },
        onclose() {
          if (!finished) throw new StreamClosedError()
        },
        onerror(err) {
          // 丟出錯誤讓 fetchEventSource 停止自動重試，由呼叫端處理
          throw err
        },
      },
    )
    // fetchEventSource 被中止時是正常結束（不丟錯），所以逾時要在這裡丟
    if (timedOut) throw new StreamTimeoutError()
  } catch (err) {
    if (timedOut) throw new StreamTimeoutError()
    // 收到 done 後自己中止的，不算錯誤
    if (controller.signal.aborted) return
    throw err
  } finally {
    clearIdleTimer()
  }
}

/** progress 事件的階段；不認得的階段（之後後端新增的）就忽略 */
function parseStage(data: string): ReplyStage | null {
  try {
    const parsed: unknown = JSON.parse(data)
    const stage =
      parsed && typeof parsed === 'object' ? (parsed as { stage?: unknown }).stage : null
    return typeof stage === 'string' && REPLY_STAGES.includes(stage) ? (stage as ReplyStage) : null
  } catch {
    return null
  }
}

function parseErrorEvent(data: string): StreamErrorEvent {
  try {
    const parsed: unknown = JSON.parse(data)
    return parsed && typeof parsed === 'object' ? (parsed as StreamErrorEvent) : {}
  } catch {
    return {}
  }
}
