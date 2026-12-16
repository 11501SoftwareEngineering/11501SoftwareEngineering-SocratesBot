import { apiClient } from './client'

/**
 * 學生聊天頁旁邊的「查詢」視窗（#309，docs/API功能規格.md「查詢對話中的名詞或內容」）。
 * 查詢跟正式對話分開存：不算回合、不影響進度，也不會寫進個人報告。
 */

const enc = encodeURIComponent

/** 後端 LookupRequest 的上限 */
export const LOOKUP_QUESTION_MAX = 1000
export const LOOKUP_QUOTE_MAX = 500

export interface LookupMessage {
  message_id: string
  sender: 'ai' | 'student'
  content: string
  /** 學生在對話中選取的文字（只有學生的問題會有） */
  quote?: string | null
  created_at: string
}

/** GET /sessions/{sessionId}/lookups */
export interface LookupHistory {
  messages: LookupMessage[]
  /** 這次對話還能查幾次 */
  remaining: number
  /** 對話結束或次數用完就是 false */
  can_ask: boolean
}

/** POST /sessions/{sessionId}/lookups */
export interface LookupAnswer {
  question: LookupMessage
  answer: LookupMessage
  remaining: number
}

export const lookupKeys = {
  list: (sessionId: string) => ['sessions', sessionId, 'lookups'] as const,
}

export const lookupsApi = {
  async list(sessionId: string) {
    const res = await apiClient.get<LookupHistory>(`/sessions/${enc(sessionId)}/lookups`)
    return res.data
  },
  /**
   * 問一個問題。失敗重送同一個問題時用同一個 request_id：後端已經存好的回答會直接回傳，不會再問一次 AI。
   */
  async ask(
    sessionId: string,
    body: { content: string; quote?: string | null; request_id: string },
  ) {
    const res = await apiClient.post<LookupAnswer>(`/sessions/${enc(sessionId)}/lookups`, body, {
      // 後端呼叫模型最多 45 秒
      timeout: 60_000,
    })
    return res.data
  },
}
