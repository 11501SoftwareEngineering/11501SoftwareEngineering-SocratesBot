import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick, ref } from 'vue'
import { mount } from '@vue/test-utils'
import type { DisplayMessage } from '../useDialogueSession'
import {
  AUTO_SEND_MS,
  COUNTDOWN_DELAY_MS,
  SILENCE_LIMIT_MS,
  useContinuousVoice,
} from '../useContinuousVoice'

const ai = (id: string, content: string): DisplayMessage =>
  ({ message_id: id, sender: 'ai', content }) as DisplayMessage
const student = (content: string): DisplayMessage =>
  ({ message_id: `s-${content}`, sender: 'student', content }) as DisplayMessage

/** 假的瀏覽器朗讀：記下正在唸的那一句，測試裡呼叫 finish() 表示唸完 */
function mockSpeechSynthesis() {
  let current: { onend: (() => void) | null; text: string } | null = null
  const spoken: string[] = []
  class FakeUtterance {
    lang = ''
    onend: (() => void) | null = null
    onerror: (() => void) | null = null
    constructor(public text: string) {}
  }
  vi.stubGlobal('SpeechSynthesisUtterance', FakeUtterance)
  vi.stubGlobal('speechSynthesis', {
    speak: (u: FakeUtterance) => {
      current = u
      spoken.push(u.text)
    },
    cancel: () => {
      current = null
    },
  })
  return {
    spoken,
    finish() {
      const u = current
      current = null
      u?.onend?.()
    },
  }
}

function setup(opts: { on?: boolean } = {}) {
  const speech = {
    isListening: ref(false),
    errorCode: ref(''),
    start: vi.fn<() => void>(() => (speech.isListening.value = true)),
    stop: vi.fn<() => void>(() => (speech.isListening.value = false)),
    cancel: vi.fn<() => void>(() => (speech.isListening.value = false)),
  }
  const draft = ref('')
  const messages = ref<DisplayMessage[]>([ai('a1', '你覺得呢？')])
  const isStreaming = ref(false)
  const canListen = ref(true)
  const send = vi.fn<(text: string) => void>(() => {
    isStreaming.value = true
  })
  let voice!: ReturnType<typeof useContinuousVoice>
  const wrapper = mount(
    defineComponent({
      setup() {
        voice = useContinuousVoice({
          speech,
          draft,
          messages,
          isStreaming,
          canSend: ref(true),
          canListen,
          send,
        })
        return () => h('div')
      },
    }),
  )
  // 按麥克風
  if (opts.on ?? true) voice.toggle()
  speech.start.mockClear()
  /** 導魷回答完 */
  async function reply(message: DisplayMessage) {
    speech.isListening.value = false
    isStreaming.value = true
    await nextTick()
    messages.value = [...messages.value, message]
    isStreaming.value = false
    await nextTick()
  }
  /** 瀏覽器自己停止收音 */
  async function browserEnds(code = '') {
    await nextTick()
    speech.errorCode.value = code
    speech.isListening.value = false
    await nextTick()
  }
  /** 學生講了一段話（辨識結果填進輸入框） */
  function say(text: string) {
    draft.value = text
    voice.heard(text)
  }
  return {
    voice,
    speech,
    draft,
    messages,
    isStreaming,
    canListen,
    send,
    say,
    reply,
    browserEnds,
    wrapper,
  }
}

describe('useContinuousVoice', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('按麥克風開始聽，再按一次停止', () => {
    const { voice, speech } = setup({ on: false })
    expect(voice.active.value).toBe(false)
    voice.toggle()
    expect(voice.active.value).toBe(true)
    expect(speech.isListening.value).toBe(true)
    voice.toggle()
    expect(voice.active.value).toBe(false)
    expect(speech.isListening.value).toBe(false)
  })

  it('講完停頓 1.5 秒自動送出：0.3 秒後開始倒數，送出前先丟掉還沒辨識完的內容', () => {
    const { voice, speech, send, say } = setup()
    say(' 我覺得可以 ')
    vi.advanceTimersByTime(COUNTDOWN_DELAY_MS - 1)
    expect(voice.countdown.value).toBe(0)
    vi.advanceTimersByTime(1)
    expect(voice.countdown.value).toBeGreaterThan(0)
    expect(voice.countdownMs).toBe(AUTO_SEND_MS - COUNTDOWN_DELAY_MS)
    vi.advanceTimersByTime(AUTO_SEND_MS - COUNTDOWN_DELAY_MS)
    expect(speech.cancel).toHaveBeenCalled()
    expect(send).toHaveBeenCalledWith('我覺得可以')
    expect(voice.countdown.value).toBe(0)
    expect(voice.active.value).toBe(true)
  })

  it('倒數中又開口：倒數重新開始', () => {
    const { send, say } = setup()
    say('我覺得')
    vi.advanceTimersByTime(1000)
    say('我覺得可以')
    vi.advanceTimersByTime(AUTO_SEND_MS - 1)
    expect(send).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(send).toHaveBeenCalledWith('我覺得可以')
  })

  it('聽的時候點輸入框：不送出，停掉連續對話，講過的字留著', () => {
    const { voice, speech, send, say, draft } = setup()
    say('我覺得可以')
    vi.advanceTimersByTime(500)
    voice.interrupt()
    vi.advanceTimersByTime(AUTO_SEND_MS)
    expect(send).not.toHaveBeenCalled()
    expect(speech.stop).toHaveBeenCalled()
    expect(voice.countdown.value).toBe(0)
    expect(voice.active.value).toBe(false)
    expect(draft.value).toBe('我覺得可以')
  })

  it('導魷回答完：自動唸出來，唸完再開始聽', async () => {
    const tts = mockSpeechSynthesis()
    const { voice, speech, reply } = setup()
    await reply(ai('a2', '為什麼？'))
    expect(tts.spoken).toEqual(['', '為什麼？'])
    expect(speech.start).not.toHaveBeenCalled()
    expect(voice.active.value).toBe(true)
    tts.finish()
    await nextTick()
    expect(speech.start).toHaveBeenCalledTimes(1)
  })

  it('unlocks speech synthesis inside the mic tap, so iOS can read later replies aloud', () => {
    const tts = mockSpeechSynthesis()
    const { voice } = setup({ on: false })
    voice.toggle()
    expect(tts.spoken).toEqual([''])
  })

  it('導魷在唸時按麥克風：全部停掉，不會再開始聽', async () => {
    mockSpeechSynthesis()
    const { voice, speech, reply } = setup()
    await reply(ai('a2', '為什麼？'))
    voice.toggle()
    await nextTick()
    expect(voice.active.value).toBe(false)
    expect(speech.start).not.toHaveBeenCalled()
  })

  it('沒按麥克風（自己打字）：回答完不會自動唸，也不會收音', async () => {
    const tts = mockSpeechSynthesis()
    const { speech, reply } = setup({ on: false })
    await reply(ai('a2', '為什麼？'))
    expect(tts.spoken).toEqual([])
    expect(speech.start).not.toHaveBeenCalled()
  })

  it('瀏覽器不能朗讀：回答完直接開始聽', async () => {
    const { speech, reply } = setup()
    await reply(ai('a2', '為什麼？'))
    expect(speech.start).toHaveBeenCalledTimes(1)
  })

  it('送出失敗（沒有新的回答）：停掉，麥克風不再亮著', async () => {
    const { voice, reply } = setup()
    await reply(student('可以'))
    expect(voice.active.value).toBe(false)
  })

  it('瀏覽器安靜太久自己停止收音：自動再開；連續 60 秒沒開口才關掉', async () => {
    const { voice, speech, browserEnds } = setup()
    vi.advanceTimersByTime(8000)
    await browserEnds('no-speech')
    expect(speech.start).toHaveBeenCalledTimes(1)
    expect(voice.active.value).toBe(true)
    vi.advanceTimersByTime(SILENCE_LIMIT_MS)
    await browserEnds('no-speech')
    expect(speech.start).toHaveBeenCalledTimes(1)
    expect(voice.active.value).toBe(false)
  })

  it('沒有麥克風權限：不重試，直接關掉', async () => {
    const { voice, speech, browserEnds } = setup()
    await browserEnds('not-allowed')
    expect(speech.start).not.toHaveBeenCalled()
    expect(voice.active.value).toBe(false)
  })

  it('視窗打開時停止收音，關掉後接著聽', async () => {
    const { voice, speech, canListen } = setup()
    canListen.value = false
    await nextTick()
    expect(speech.isListening.value).toBe(false)
    expect(voice.active.value).toBe(false)
    canListen.value = true
    await nextTick()
    expect(speech.start).toHaveBeenCalledTimes(1)
    expect(voice.active.value).toBe(true)
  })
})
