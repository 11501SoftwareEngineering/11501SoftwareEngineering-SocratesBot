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
  /** 依使用順序：第一把是主要 key，其餘是備用 */
  api_keys: ApiKey[]
}

export interface AiSettings extends ApiKeys {
  default_model: { id: string; name: string } | null
}

export const aiKeys = {
  usage: ['ai', 'usage'] as const,
  settings: ['ai', 'settings'] as const,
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
