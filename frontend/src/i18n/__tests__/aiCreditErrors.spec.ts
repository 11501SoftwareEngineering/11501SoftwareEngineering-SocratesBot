import { describe, expect, it } from 'vitest'
import { AxiosError } from 'axios'
import { translate } from '@/i18n'
import { getApiErrorMessage } from '@/lib/utils'

function httpError(status: number, data: unknown) {
  const error = new AxiosError('failed')
  error.response = { status, data } as AxiosError['response']
  return error
}

describe('getApiErrorMessage for empty AI credit', () => {
  it('shows the explicit credit copy for the owner-only credit detail', () => {
    expect(getApiErrorMessage(httpError(502, { detail: 'AI credits insufficient' }))).toBe(
      translate('errors.api.aiCreditsInsufficient'),
    )
  })

  it('keeps the generic copy when the credit detail is not returned', () => {
    expect(getApiErrorMessage(httpError(502, { detail: 'Inquiry generation failed' }))).not.toBe(
      translate('errors.api.aiCreditsInsufficient'),
    )
  })
})
