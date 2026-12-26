import { afterEach, describe, expect, it, vi } from 'vitest'
import { i18n, setLocale } from '@/i18n'
import { useSpeech } from '../useSpeech'

describe('useSpeech', () => {
  afterEach(async () => {
    vi.unstubAllGlobals()
    await setLocale('zh-TW')
  })

  it('reads aloud in the current interface language, even after it changes', async () => {
    const spoken: string[] = []
    vi.stubGlobal(
      'SpeechSynthesisUtterance',
      class {
        lang = ''
      },
    )
    vi.stubGlobal('speechSynthesis', {
      speak: (u: { lang: string }) => spoken.push(u.lang),
      cancel: () => {},
    })
    const { speak } = useSpeech()

    speak('m1', '你好')
    await setLocale('en')
    speak('m2', 'Hello')
    await setLocale('es')
    speak('m3', 'Hola')

    expect(i18n.global.locale.value).toBe('es')
    expect(spoken).toEqual(['zh-TW', 'en-US', 'es-ES'])
  })
})
