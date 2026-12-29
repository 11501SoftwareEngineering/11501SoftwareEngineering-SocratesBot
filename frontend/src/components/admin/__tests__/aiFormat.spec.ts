import { describe, expect, it } from 'vitest'
import { translate } from '@/i18n'
import { errorReasonLabel } from '../aiFormat'

describe('errorReasonLabel', () => {
  it('labels HTTP 402 as out of credit for admins', () => {
    expect(errorReasonLabel('http_402')).toBe(
      translate('adminConsole.ai.reasons.insufficientCredits'),
    )
  })

  it('keeps other HTTP codes as a plain HTTP label', () => {
    expect(errorReasonLabel('http_429')).toBe(
      translate('adminConsole.ai.reasons.http', { code: '429' }),
    )
  })
})
