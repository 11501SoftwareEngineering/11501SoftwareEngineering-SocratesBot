import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import type { DisplayMessage } from '@/composables/useDialogueSession'
import { useSpeech } from '@/composables/useSpeech'

/** 停頓多久算講完（從最後一次聽到聲音算起） */
export const AUTO_SEND_MS = 1500
/** 停頓多久才開始顯示倒數：講話中辨識結果一直進來，倒數條不要一直閃 */
export const COUNTDOWN_DELAY_MS = 300
/** 一直沒開口多久就自己關掉麥克風 */
export const SILENCE_LIMIT_MS = 60_000

interface SpeechControl {
  isListening: Ref<boolean>
  /** 最近一次停下來的原因；空字串或 no-speech（沒聽到聲音）可以再開，其他（沒權限…）不行 */
  errorCode: Ref<string>
  start: () => void
  stop: () => void
  cancel: () => void
}

/**
 * 連續對話（#304，像 Siri 一樣全語音）。沒有另外的開關：按麥克風就開始，再按一次就停。
 *   講話 → 停頓 1.5 秒自動送出 → 導魷回答完自動唸出來 → 唸完自動再開麥克風 → 講話 …
 *
 * - 規則只有一條：麥克風亮著（active）＝連續對話中；沒亮＝自己打字、自己送出
 * - 停頓 0.3 秒後輸入框底下出現一條線慢慢縮短（design-lab 14 號 B），縮完就送出；倒數中再開口就重來
 * - 聽的時候點輸入框（interrupt()）：不送出、停掉連續對話，講過的字留著讓學生自己改
 * - 導魷唸的時候不收音，免得把導魷的聲音也辨識進去；麥克風按鈕還是亮著，按了就全部停掉
 * - 瀏覽器安靜一陣子會自己停止收音：自動再開，連續 60 秒沒開口才真的關掉
 * - 瀏覽器不支援朗讀時，回答完直接開始聽
 * - 對話結束、回合用完、有視窗打開（canListen = false）時不收音；送出失敗就停掉
 *
 * 用法（ChatView）：
 *   const voice = useContinuousVoice({ speech, draft, messages, isStreaming, canSend, canListen, send })
 *   useSpeechInput 的 onText 裡呼叫 voice.heard(text)；麥克風按鈕呼叫 voice.toggle()
 */
export function useContinuousVoice(options: {
  speech: SpeechControl
  draft: Ref<string>
  messages: Ref<DisplayMessage[]>
  isStreaming: Ref<boolean>
  /** 現在可以送出（有字、沒在送、回合還有） */
  canSend: Ref<boolean>
  /** 可以收音（對話還開著、回合還有、沒有視窗擋住） */
  canListen: Ref<boolean>
  send: (text: string) => void
}) {
  const { speech, draft, messages, isStreaming, canSend, canListen, send } = options
  const tts = useSpeech()

  const active = ref(false)

  /** 倒數中：值是這次倒數的編號（每次重來 +1，讓倒數條的動畫重新開始）；0 表示沒有倒數 */
  const countdown = ref(0)
  let countdownId = 0
  /** 倒數條要跑多久（毫秒） */
  const countdownMs = AUTO_SEND_MS - COUNTDOWN_DELAY_MS
  let showTimer: ReturnType<typeof setTimeout> | undefined
  let sendTimer: ReturnType<typeof setTimeout> | undefined
  /** 正在等停頓（還沒送出、沒被取消） */
  let armed = false
  /** 從什麼時候開始沒聽到聲音 */
  let quietSince = 0
  /** 導魷正在唸的那一則；null＝沒在唸 */
  const speakingId = ref<string | null>(null)

  function clearTimers() {
    clearTimeout(showTimer)
    clearTimeout(sendTimer)
    armed = false
    countdown.value = 0
  }

  /** 語音辨識有新內容（useSpeechInput 的 onText）：重新開始等停頓 */
  function heard(text: string) {
    if (!active.value || !canListen.value || !text.trim()) return
    clearTimers()
    quietSince = Date.now()
    showTimer = setTimeout(() => (countdown.value = ++countdownId), COUNTDOWN_DELAY_MS)
    sendTimer = setTimeout(autoSend, AUTO_SEND_MS)
    armed = true
  }

  function autoSend() {
    clearTimers()
    if (!canSend.value) return
    // 先丟掉還沒辨識完的尾巴，不然送出後又被填回輸入框
    speech.cancel()
    send(draft.value.trim())
  }

  /** 開始收音（已經在聽、導魷在唸或在回答、現在不能聽就不動） */
  function listen() {
    if (!active.value || !canListen.value || isStreaming.value) return
    if (speech.isListening.value || speakingId.value !== null) return
    speech.start()
    // 沒開成功（瀏覽器拒絕）：麥克風不能還亮著
    if (!speech.isListening.value) stop()
  }

  function start() {
    if (active.value || !canListen.value) return
    // 學生自己按喇叭在聽朗讀時按麥克風：先停掉，免得收到導魷的聲音
    tts.stop()
    tts.unlock()
    active.value = true
    quietSince = Date.now()
    listen()
  }

  function stop() {
    if (!active.value) return
    active.value = false
    clearTimers()
    speech.stop()
    if (speakingId.value !== null) tts.stop()
    speakingId.value = null
  }

  /** 聽的時候點了輸入框：學生想自己改字，不自動送出 */
  function interrupt() {
    if (speech.isListening.value || armed) stop()
  }

  // 導魷回答完（串流結束）：唸出來，唸完再收音；開始送出（包括自己按送出）就停掉倒數
  watch(isStreaming, (streaming, was) => {
    if (streaming) clearTimers()
    if (streaming || !was || !active.value) return
    const reply = messages.value[messages.value.length - 1]
    if (!reply || reply.sender !== 'ai' || reply.pending || !reply.content) {
      stop()
      return
    }
    quietSince = Date.now()
    if (tts.supported) {
      speakingId.value = reply.message_id
      tts.speak(reply.message_id, reply.content)
    } else {
      listen()
    }
  })
  // 唸完（或學生按喇叭停掉）就開始收音
  watch(
    () => speakingId.value !== null && tts.isSpeaking(speakingId.value),
    (speaking, was) => {
      if (speaking || !was) return
      speakingId.value = null
      quietSince = Date.now()
      listen()
    },
  )

  // 瀏覽器自己停止收音（安靜太久）：再開；沒權限、沒麥克風、太久沒開口就關掉
  watch(speech.isListening, (listening) => {
    // armed：已經講完在等送出，讓倒數走完
    if (listening || armed || !active.value || !canListen.value || isStreaming.value) return
    const recoverable = !speech.errorCode.value || speech.errorCode.value === 'no-speech'
    if (recoverable && Date.now() - quietSince < SILENCE_LIMIT_MS) listen()
    else stop()
  })

  // 不能聽了（對話結束、視窗打開）就先停；又可以聽了（例如按「繼續對話」關掉視窗）就接著聽
  watch(canListen, (ok) => {
    if (ok) {
      quietSince = Date.now()
      listen()
    } else if (active.value) {
      clearTimers()
      speech.stop()
    }
  })

  onBeforeUnmount(stop)

  return {
    /** 連續對話中（麥克風按鈕亮著） */
    active: computed(() => active.value && canListen.value),
    /** 倒數編號（0＝沒有倒數）；當 key 用，讓倒數條重新跑 */
    countdown: computed(() => countdown.value),
    countdownMs,
    heard,
    interrupt,
    toggle: () => (active.value ? stop() : start()),
  }
}
