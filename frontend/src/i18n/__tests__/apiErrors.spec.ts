import { describe, expect, it } from 'vitest'
import { AxiosError } from 'axios'
import { translate } from '@/i18n'
import { StreamTimeoutError } from '@/composables/useChatStream'
import { getApiErrorMessage } from '@/lib/utils'

/** 做一個帶回應的 axios 錯誤 */
function httpError(status: number, data: unknown) {
  const error = new AxiosError('failed')
  error.response = { status, data } as AxiosError['response']
  return error
}

describe('getApiErrorMessage 逾時與連線', () => {
  it('axios 逾時（ECONNABORTED／ETIMEDOUT）顯示 timeout', () => {
    for (const code of ['ECONNABORTED', 'ETIMEDOUT']) {
      expect(getApiErrorMessage(new AxiosError('t', code))).toBe(translate('errors.timeout'))
    }
  })

  it('沒有回應的其他錯誤顯示 network', () => {
    expect(getApiErrorMessage(new AxiosError('n', 'ERR_NETWORK'))).toBe(translate('errors.network'))
  })

  it('504 沒有 detail（例如 nginx HTML 頁）顯示 timeout', () => {
    expect(getApiErrorMessage(httpError(504, '<html>504</html>'))).toBe(translate('errors.timeout'))
  })

  it('502／503 沒有 detail 顯示暫時無法使用', () => {
    for (const status of [502, 503]) {
      expect(getApiErrorMessage(httpError(status, ''))).toBe(translate('errors.unavailable'))
    }
  })

  it('後端 504 的 detail 翻成 AI 產生逾時', () => {
    const detail =
      'Course setup took longer than 45 seconds and was stopped. Your input was kept; try again or shorten the description.'
    expect(getApiErrorMessage(httpError(504, { detail }))).toBe(
      translate('errors.api.generationTimeout'),
    )
  })

  it('串流閒置逾時顯示 streamTimeout', () => {
    expect(getApiErrorMessage(new StreamTimeoutError(), 'fallback')).toBe(
      translate('errors.streamTimeout'),
    )
  })
})
