import { apiClient } from './client'
import { translate } from '@/i18n'

/**
 * 老師的 AI 金鑰、用量、預設模型（docs/API功能規格.md v0.2「AI 金鑰與用量」）。
 */

/** 用量的階段（規格沒有定義 by_stage 的格式，這是前端先假設的，後端做好後要核對） */
export type UsageStage = 'setup' | 'dialogue' | 'report' | 'summary'

export const USAGE_STAGES: { value: UsageStage; label: string }[] = (
  ['setup', 'dialogue', 'report', 'summary'] as const
).map((value) => ({
  value,
  get label() {
    return translate(`usageStages.${value}`)
  },
}))

export interface StageUsage {
  stage: UsageStage
  request_count: number
  /** 有任何一次用量不明時是 null（不是 0） */
  total_tokens: number | null
  input_tokens: number | null
  output_tokens: number | null
  cost_usd: number | null
}

export interface AiUsage {
  /** 例如 "2026-11" */
  month: string
  /** 有任何一次用量不明時是 null（不是 0），畫面顯示「—」 */
  total_tokens: number | null
  input_tokens: number | null
  output_tokens: number | null
  request_count: number
  by_stage: StageUsage[]
  /** 沒有資料時是 null，不代表 0 */
  cost_usd: number | null
  cost_source: string | null
  updated_at: string | null
}

export interface ApiKey {
  id: string
  masked_key: string
  created_at: string
}

export interface ApiKeys {
  configured: boolean
  /** 依使用順序：第一把優先，其餘依序備用 */
  api_keys: ApiKey[]
}

export interface AiSettings extends ApiKeys {
  default_model: { id: string; name: string } | null
}

/** 測試失敗的原因；對應翻譯 ai.modelFailed.* */
export type ModelTestReason =
  | 'invalid_key'
  | 'no_credit'
  | 'model_not_found'
  | 'unsupported_format'
  | 'rate_limited'
  | 'timeout'
  | 'provider_error'

/** 通過時附上價格 */
export interface ModelTest extends ModelPrice {
  ok: boolean
  latency_ms: number
  reason: ModelTestReason | null
}

/** 每百萬 token 的美元價格；沒有固定價格或查不到時是 null */
export interface ModelPrice {
  model_id: string
  input_price_usd: number | null
  output_price_usd: number | null
}

/** 作者/模型，後面可以接 :free 這類版本（規則同後端） */
export const MODEL_ID_PATTERN = /^~?[A-Za-z0-9][\w.-]*\/[A-Za-z0-9][\w.:-]*$/
export const MODEL_ID_MAX = 128
export const OPENROUTER_MODELS_URL = 'https://openrouter.ai/models'
export const openRouterModelUrl = (modelId: string) => `https://openrouter.ai/${modelId}`

export const aiKeys = {
  usage: ['ai', 'usage'] as const,
  settings: ['ai', 'settings'] as const,
  modelPrice: (modelId?: string) => ['ai', 'model-price', modelId] as const,
}

export const aiApi = {
  async usage() {
    const res = await apiClient.get<AiUsage>('/users/me/ai/usage')
    return res.data
  },
  async settings() {
    const res = await apiClient.get<AiSettings>('/users/me/ai/settings')
    return res.data
  },
  async addApiKey(api_key: string) {
    const res = await apiClient.post<ApiKeys>('/users/me/ai/api-keys', { api_key })
    return res.data
  },
  /** 要帶全部的 key；清單已在別的分頁改過時回 409 */
  async orderApiKeys(key_ids: string[]) {
    const res = await apiClient.put<ApiKeys>('/users/me/ai/api-keys/order', { key_ids })
    return res.data
  },
  removeApiKey(id: string) {
    return apiClient.delete(`/users/me/ai/api-keys/${id}`)
  },
  /** 用老師的 key 送出一次真實請求。模型不能用也是 200，看 ok 和 reason */
  async testModel(model_id: string) {
    const res = await apiClient.post<ModelTest>(
      '/users/me/ai/model/test',
      { model_id },
      // 後端最多等模型 60 秒
      { timeout: 70_000 },
    )
    return res.data
  },
  /** 目前預設模型在 OpenRouter 的公開價格（免費查詢） */
  async modelPrice() {
    const res = await apiClient.get<ModelPrice>('/users/me/ai/model/price')
    return res.data
  },
  /** 只能儲存最近一次測試通過的模型，否則 422 */
  async setDefaultModel(model_id: string) {
    const res = await apiClient.patch<{ default_model: { id: string; name: string } }>(
      '/users/me/ai/model',
      { model_id },
    )
    return res.data
  },
}

/** 金額顯示：null 顯示「—」 */
export function formatUsd(value: number | null | undefined, digits = 2) {
  return value == null ? '—' : `US$${value.toFixed(digits)}`
}

/** 模型單價：至少兩位小數；便宜的模型（例如 0.075）多顯示幾位，不四捨五入成 0.08 */
export function formatPrice(value: number) {
  return `US$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}`
}
