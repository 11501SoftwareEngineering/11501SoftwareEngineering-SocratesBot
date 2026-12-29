import type { ClassValue } from 'clsx'
import axios from 'axios'
import { clsx } from 'clsx'
import { extendTailwindMerge } from 'tailwind-merge'
import { translate } from '@/i18n'

// Teach the merger our typography and shadow tokens so it preserves colors.
const mergeClasses = extendTailwindMerge({
  extend: {
    classGroups: {
      'font-size': [
        'text-header',
        'text-page-title',
        'text-h1-title',
        'text-footer',
        'text-h2-title',
        'text-body',
        'text-body-lg',
        'text-caption',
      ],
      shadow: ['shadow-elevated', 'shadow-input'],
    },
  },
})

export function cn(...inputs: ClassValue[]) {
  return mergeClasses(clsx(inputs))
}

// 後端回傳的錯誤訊息是英文，這裡對應到 i18n 的 errors.api.*，畫面會顯示目前介面語言的文字。
// 後端新增錯誤訊息時，把英文原文加進來，再到語言檔加上翻譯。
// 用 [英文原文, key] 的清單建 Map（不用物件屬性，避免 SonarCloud 把含 password 的屬性誤判成寫死的密碼）
const API_ERROR_KEYS = new Map<string, string>([
  // 系統更新中（nginx 在後端暫時不在時回 503 maintenance；畫面上方另有橫幅）
  ['maintenance', 'maintenance'],
  // 只有付費的老師自己會收到這句（後端 CREDITS_EXHAUSTED_DETAIL）；其他人是一般的暫時無法使用
  ['AI credits insufficient', 'aiCreditsInsufficient'],
  ['Invalid account or password', 'invalidLogin'],
  ['Account already exists', 'accountExists'],
  ['Account name reserved', 'accountReserved'],
  ['Not authenticated or token expired', 'notAuthenticated'],
  ['Current password is incorrect', 'password.wrong'],
  ['New password must be different from the current password', 'password.same'],
  ['Password change required', 'password.changeRequired'],
  ['Invalid language code', 'invalidLanguage'],
  ['CSRF token missing or mismatch', 'csrf'],
  ['Admin privileges required', 'adminRequired'],
  ['Teacher privileges required', 'teacherRequired'],
  ['Student privileges required', 'studentRequired'],
  ['Course instructor required', 'instructorRequired'],
  ['Course membership required', 'membershipRequired'],
  ['Only the course creator can delete this course', 'creatorOnly'],
  ['Teacher not found', 'teacherNotFound'],
  ['Cannot delete elevated admin account', 'cannotDeleteAdmin'],
  ['Course not found', 'courseNotFound'],
  ['Course not found for this invitation code', 'inviteNotFound'],
  ['Invalid invitation code format', 'inviteFormat'],
  ['Already a member of this course', 'alreadyMember'],
  ['Cannot rejoin after leaving this course', 'cannotRejoin'],
  ['Could not allocate invitation code; retry later', 'inviteUnavailable'],
  ['Topic not found', 'topicNotFound'],
  ['Session not found', 'sessionNotFound'],
  ['Dialogue is not completed', 'sessionNotCompleted'],
  ['Report not found', 'reportNotStarted'],
  ['Not Found', 'notFound'],
  ['Too many login attempts. Try again later.', 'tooManyLogins'],
  ['Too many AI requests. Try again later.', 'tooManyAiRequests'],
  ['Cannot reset elevated admin account password', 'cannotResetAdmin'],
  ['Teacher or TA privileges required', 'staffRequired'],
  ['Course teacher required', 'teacherOnly'],
  ['Teachers and TAs cannot leave a course this way', 'staffCannotLeave'],
  ['Course membership changed concurrently; retry', 'membershipChanged'],
  ['Account not found', 'accountNotFound'],
  ['Admins cannot be TAs', 'adminCannotBeTa'],
  ['Teacher accounts cannot be TAs', 'teacherCannotBeTa'],
  ['Already a TA of this course', 'alreadyTa'],
  ['Blacklisted from this course', 'blacklisted'],
  ['User is blacklisted; unblock before assigning as TA', 'blacklistedTa'],
  ['Only students can be blacklisted', 'onlyStudentsBlacklist'],
  ['Student not found', 'studentNotFound'],
  ['Already a teacher or TA of this course', 'alreadyStaff'],
  ['TA not found', 'taNotFound'],
  ['Teacher API key cannot be read', 'apiKeyUnreadable'],
  ['Teacher API key is not configured', 'apiKeyMissing'],
  ['API key already added', 'apiKeyDuplicate'],
  ['API key limit reached', 'apiKeyLimit'],
  ['API keys changed', 'apiKeysChanged'],
  ['Invalid model id', 'invalidModel'],
  ['Model has not passed the test', 'modelNotTested'],
  ['Model call failed', 'modelFailed'],
  ['Inquiry generation failed', 'generationFailed'],
  ['Inquiry was updated', 'setupChanged'],
  ['Topic is not in setup', 'topicNotInSetup'],
  ['Topic is still in setup', 'topicInSetup'],
  ['Topic is in summary', 'topicInSummary'],
  ['Dialogue is not accepting replies', 'dialogueClosed'],
  ['Turn cap reached', 'turnCapReached'],
  ['Another reply is in progress', 'replyInProgress'],
  ['Inquiry goal is not met', 'goalNotMet'],
  ['No ready reports', 'noReadyReports'],
  ['Summary not found', 'summaryNotFound'],
  ['No published summary', 'noPublishedSummary'],
  ['Summary contains a name or identifier', 'summaryHasName'],
  ['Summary discussion failed', 'discussionFailed'],
  ['Summary discussion took too long and was stopped', 'discussionTimeout'],
  ['Summary discussion exceeds the model budget', 'discussionTooLong'],
  ['Class summary is not ready for discussion', 'discussionNotReady'],
  ['Dialogue has already ended', 'dialogueEnded'],
  ['Finish early requires three student answers', 'finishTooEarly'],
  ['Inquiry milestones are not met', 'inquiryMilestonesNotMet'],
  ['Inquiry core question is not resolved', 'inquiryCoreNotReady'],
  ['Dialogue is not report-eligible', 'sessionNotCompleted'],
  ['Dialogue changed while replying', 'dialogueChanged'],
  ['Dialogue is not accepting lookups', 'lookupClosed'],
  ['Lookup limit reached', 'lookupLimit'],
  ['Another lookup is in progress', 'lookupInProgress'],
  ['Internal Server Error', 'server'],
  // 後端 504：AI 產生課程設定逾時（45 秒）。第二筆是 OpenAPI 文件裡的摘要標題，一併收進來
  [
    'Course setup took longer than 45 seconds and was stopped. Your input was kept; try again or shorten the description.',
    'generationTimeout',
  ],
  ['Model generation timed out', 'generationTimeout'],
])

/** 後端訊息裡帶變數的（權限名稱、缺少的欄位），用開頭比對 */
function apiErrorPatternKey(detail: string) {
  if (/^Course teacher or TA with \w+ permission required$/.test(detail))
    return 'permissionRequired'
  if (detail.startsWith('Incomplete setup:')) return 'incompleteSetup'
  return undefined
}

// 統一從 axios 錯誤裡撈出後端回傳的錯誤訊息，避免每個畫面都自己寫
// `catch (err: any)` 去猜 err.response.data.detail 長怎樣。
export function getApiErrorMessage(error: unknown, fallback?: string): string {
  if (axios.isAxiosError(error)) {
    if (!error.response) {
      // 請求逾時（axios timeout）跟真的連不上要分開講
      if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT')
        return translate('errors.timeout')
      return translate('errors.network')
    }
    const detail = error.response.data?.detail
    if (typeof detail === 'string') {
      if (detail === 'Request validation failed') return translate('errors.validation')
      const key = API_ERROR_KEYS.get(detail) ?? apiErrorPatternKey(detail)
      return key ? translate(`errors.api.${key}`) : detail
    }
    // FastAPI 欄位驗證錯誤（422）的 detail 是陣列
    if (Array.isArray(detail)) return translate('errors.validation')
    // 沒有 detail 的閘道錯誤（例如 nginx 的 HTML 錯誤頁）：504 是逾時，502／503 是暫時無法使用
    if (error.response.status === 504) return translate('errors.timeout')
    if (error.response.status === 502 || error.response.status === 503)
      return translate('errors.unavailable')
  }
  // 串流閒置逾時（useChatStream 丟出的 StreamTimeoutError；用名稱判斷，避免 lib 反向依賴 composables）
  if (error instanceof Error && error.name === 'StreamTimeoutError')
    return translate('errors.streamTimeout')
  return fallback ?? translate('errors.generic')
}
/** 日期時間顯示成 YYYY-MM-DD HH:mm（台北時區） */
export function formatDateTime(value: string | null | undefined) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('sv-SE', {
    timeZone: 'Asia/Taipei',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
}

/** 日期顯示成 YYYY-MM-DD（台北時區） */
/** 網址上的 ?page=：只接受 1 以上的整數，其他（2.5、Infinity、abc、沒有）都是第 1 頁 */
export function parsePage(value: unknown): number {
  const page = Number(value)
  return Number.isInteger(page) && page >= 1 ? page : 1
}

export function formatDate(value: string | null | undefined) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString('sv-SE', { timeZone: 'Asia/Taipei' })
}
