import { translate } from '@/i18n'

/** 管理員 AI 頁共用的數字格式：不明的值（null）顯示「—」，不顯示成 0 */
export const formatCount = (n: number | null | undefined) =>
  n == null ? '—' : n.toLocaleString('en-US')

/** 失敗率 0.125 → 12.5% */
export const formatRate = (rate: number | null | undefined) =>
  rate == null ? '—' : `${(rate * 100).toLocaleString('en-US', { maximumFractionDigits: 1 })}%`

/** 耗時 812 → 812 ms，4200 → 4.2 s */
export const formatLatency = (ms: number | null | undefined) =>
  ms == null ? '—' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`

/** 日期範圍沒有顛倒（DateRangeFilter 會修正網址，修正前先不查詢，免得後端回 422） */
export const isDateRangeOrdered = (from: string, to: string) => !from || !to || from <= to

const KNOWN_REASONS = [
  'timeout',
  'transport_error',
  'cancelled',
  'no_response',
  'output_truncated',
  'content_filter',
  'model_refusal',
  'provider_error',
  'schema_validation',
  'invalid_progress_evidence',
  'output_validation',
  'invalid_output_json',
  'invalid_response_json',
  'invalid_response_envelope',
  'missing_content',
  'non_object_output',
] as const

/** 失敗原因代碼 → 文字；http_429 → 「HTTP 429」；不認得的代碼原樣顯示 */
export function errorReasonLabel(reason: string | null | undefined) {
  if (!reason) return ''
  // 402 是供應商額度用完；管理員不論是哪一把 key 都要看得出來
  if (reason === 'http_402') return translate('adminConsole.ai.reasons.insufficientCredits')
  const http = /^http_(\d{3})$/.exec(reason)
  if (http) return translate('adminConsole.ai.reasons.http', { code: http[1] })
  if ((KNOWN_REASONS as readonly string[]).includes(reason))
    return translate(`adminConsole.ai.reasons.${reason}`)
  return reason
}
