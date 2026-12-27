import { computed, onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { useRouter } from 'vue-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { useI18n } from 'vue-i18n'
import { courseKeys } from '@/api/courses'
import {
  isOpeningTranslationError,
  sessionKeys,
  sessionsApi,
  type DialogueStatus,
  type EndingReason,
  type SessionMessage,
} from '@/api/sessions'
import { useChatStream, type ReplyStage, type StreamDone } from '@/composables/useChatStream'
import { playEndingTransition } from '@/composables/useEndingTransition'
import { prefersReducedMotion } from '@/composables/useTactile'
import { createTypewriter, type Typewriter } from '@/composables/createTypewriter'
import { useCourseTopics } from '@/composables/useCourse'
import { getApiErrorMessage } from '@/lib/utils'
import { useAuthStore } from '@/stores/auth'

/**
 * 畫面上的訊息：
 * - pending：AI 回覆還沒有文字（顯示「…」），progress 是後端回報的階段（正在理解你的回答／正在分析／正在想下一個問題）
 * - streaming：已經開始出現文字、還沒打完（文字還在增加）
 */
export interface DisplayMessage extends SessionMessage {
  pending?: boolean
  progress?: ReplyStage
  streaming?: boolean
}

/** 減少動態效果時：結束分隔線停留多久再跳到報告頁 */
export const ENDING_DELAY_MS = 3000
/** 結束分隔線出現多久後開始播結束轉場 */
export const TRANSITION_AT_MS = 1800

/**
 * 學生和導魷的一段對話：讀對話、送出、串流、重試、回合、達成目標視窗、提早結束、結束跳報告。
 * 只管資料和流程，不管畫面；聊天畫面（ChatView）和之後的沉浸模式共用這一份。
 *
 * API（docs/API功能規格.md v0.2「題目對話階段」）：
 *   GET  /courses/{courseId}/topics                 題目名稱、本人的 session_id
 *   POST /topics/{topicId}/sessions                 第一次進入時建立 Session
 *   GET  /sessions/{sessionId}/messages             歷史訊息、回合數（original=true 時開場訊息用老師的原文）
 *   POST /sessions/{sessionId}/messages/stream      送出回答，SSE 逐段接收回覆
 *   POST /sessions/{sessionId}/end                  結束對話：complete／continue（達成目標時的選擇）、finish（提早結束）
 * 結束規則（後端 #267、負責人決定）：
 *   - AI 判斷達成目標（awaiting_end_consent）→ 打開「導魷覺得心滿意足」視窗（consentOpen）：
 *     結束對話＝complete，繼續對話（或關掉視窗）＝continue
 *   - 技術債：後端在學生按過「繼續」後每一回合還是會再設 awaiting_end_consent。
 *     暫時由前端記住「這段對話按過繼續」（localStorage），之後不再自動跳出；學生要結束就按右上的按鈕。
 *     後端提供對應欄位後改用後端的值，拿掉 consentDeclined。
 *   - 回合用完 → 後端自動結束（session_status: ended、ending_reason: turn_limit），不用學生按
 *   - 四項與核心問題皆通過證據檢核、後端允許時（can_finish_early），可以按「提早結束」（showFinishButton）：
 *     已經達成目標 → 打開同一個「導魷覺得心滿意足」視窗（結束＝complete，結束原因記成達成目標）；
 *     還沒達成 → 先確認（finishOpen）再送 finish
 *   - 不提供「放棄」：尚未達成四項證據的學生可以直接離開，對話留著之後可以回來（後端的 abandon 不用）
 *   - 對話一結束（三種方式都一樣）：ending 變成 true，畫面顯示 endingText，停一下讓學生看完最後一句，
 *     接著播結束轉場（EndingTransition：導魷帶著泡泡從左下游到右上，斜向色塊蓋住畫面時換到報告頁，再退開）；
 *     減少動態效果時不播轉場，停 3 秒直接跳。報告頁本身會顯示「正在整理」並自動更新；
 *     已經結束的對話打開時直接跳過去，不播轉場
 *   - completed、ended 後端都會自動開始產生報告；這裡還是會呼叫一次 startReport（可重複呼叫），相容還沒更新的後端
 *
 * 用法：
 *   const dialogue = useDialogueSession({ courseId, topicId, onBeforeSend: () => speech.cancel() })
 *   dialogue.send('我覺得…')
 */
export function useDialogueSession(options: {
  courseId: MaybeRefOrGetter<string>
  topicId: MaybeRefOrGetter<string>
  /** 確定要送出前呼叫（例如停掉語音輸入，不然辨識結果會再填回輸入框） */
  onBeforeSend?: () => void
  /** 送出時回傳 true：這則回覆收到就顯示，不用打字機（畫面自己有打字機時用，例如沉浸模式） */
  instantReply?: () => boolean
}) {
  const { t } = useI18n()
  const router = useRouter()
  const queryClient = useQueryClient()
  const authStore = useAuthStore()
  const courseId = computed(() => toValue(options.courseId))
  const topicId = computed(() => toValue(options.topicId))

  const { data: course } = useCourseTopics(courseId)
  const topic = computed(() => course.value?.topics.find((t) => t.topic_id === topicId.value))

  // 1. 找到本人的 Session：列表有 session_id 就用，沒有就建立一個
  const sessionQuery = useQuery({
    queryKey: computed(() => [
      'topics',
      topicId.value,
      'my-session',
      topic.value?.session_id ?? '',
    ]),
    enabled: () => !!topic.value,
    queryFn: async () =>
      topic.value?.session_id ?? (await sessionsApi.create(topicId.value)).session_id,
    staleTime: Infinity,
    retry: false,
  })
  const sessionId = computed(() => sessionQuery.data.value ?? '')
  /** 對話結束後直接到這裡 */
  const reportLink = computed(() => ({
    name: 'StudentReport',
    params: { courseId: courseId.value, sessionId: sessionId.value, tab: 'personal' },
  }))

  // 2. 歷史訊息
  const { isStreaming, streamMessage } = useChatStream()
  /** 送出後到這則回覆完全結束（串流、打字機打完、失敗後校準紀錄）為止都是 true */
  const sending = ref(false)
  /** 回覆還沒結束：不能送出、不重新讀訊息、先不跳出達成目標視窗 */
  const replying = computed(() => sending.value || isStreaming.value)
  let typer: Typewriter | undefined
  onBeforeUnmount(() => typer?.stop())
  /**
   * 開場訊息翻譯失敗（502／503／逾時）時，學生按「載入原文」→ 改用老師的原文，不再卡在錯誤畫面。
   * 學生換語言時重設，讓後端再翻譯一次。
   */
  const showOriginal = ref(false)
  /** 畫面上的訊息是不是原文（重新翻譯成功前都保持 true，提示條才不會先消失） */
  const showingOriginal = ref(false)
  watch(
    () => authStore.user?.preferred_language,
    () => (showOriginal.value = false),
  )
  const messagesQuery = useQuery({
    queryKey: computed(() => sessionKeys.messages(sessionId.value)),
    queryFn: async () => {
      const original = showOriginal.value
      const data = await sessionsApi.messages(sessionId.value, { original })
      showingOriginal.value = original
      return data
    },
    enabled: () => !!sessionId.value && !replying.value,
    retry: false,
    // 串流進行中不要被重新整理的資料蓋掉
    refetchOnWindowFocus: false,
  })

  const messages = ref<DisplayMessage[]>([])
  let displayedSessionId = ''
  const maxTurns = ref(0)
  const usedTurns = ref(0)
  const status = ref<DialogueStatus>('open')
  const endingReason = ref<EndingReason | null>(null)
  /** AI 判斷達成目標、等學生選擇 */
  const awaitingConsent = ref(false)
  /** 四項與核心問題都已通過本輪證據檢核：可以提早結束 */
  const canFinishEarly = ref(false)
  /** AI 判斷達成過目標（一旦達成就一直是 true） */
  const goalReached = ref(false)
  /** 正在顯示結束分隔線、等待跳轉 */
  const ending = ref(false)
  let endingTimer: ReturnType<typeof setTimeout> | undefined
  onBeforeUnmount(() => clearTimeout(endingTimer))

  /** 對話結束、可以看報告了（達成目標後結束，或回合用完／提早結束） */
  const finished = computed(() => status.value === 'completed' || status.value === 'ended')

  watch(
    [sessionId, () => messagesQuery.data.value],
    ([id, data]) => {
      if (!data || sending.value) return
      // Ignore a history request that predates the successfully committed reply.
      if (id === displayedSessionId && data.completed_turns < usedTurns.value) return
      displayedSessionId = id
      messages.value = data.messages.map((m) => ({ ...m }))
      maxTurns.value = data.max_turns ?? 0
      usedTurns.value = data.completed_turns
      status.value = data.session_status
      endingReason.value = data.ending_reason ?? null
      awaitingConsent.value = data.session_status === 'open' && data.awaiting_end_consent
      canFinishEarly.value = !!data.can_finish_early
      goalReached.value = !!data.goal_reached
      // 已經結束的對話（重新整理、從別的頁面進來）：直接到報告頁；正在播結束動畫時不打斷
      if ((data.session_status === 'completed' || data.session_status === 'ended') && !ending.value)
        markFinished(false)
    },
    { immediate: true },
  )

  const loading = computed(
    () => !course.value || sessionQuery.isPending.value || messagesQuery.isPending.value,
  )
  const loadError = computed(() => sessionQuery.error.value ?? messagesQuery.error.value)
  /** 不能再回答：放棄了、老師產生摘要時被關閉，或題目已經進入摘要階段 */
  const closed = computed(
    () =>
      status.value === 'abandoned' ||
      status.value === 'closed_by_summary' ||
      (topic.value?.topic_status === 'summary' && !finished.value),
  )
  /** 剩餘回合；題目沒設定上限時 maxTurns 是 0 */
  const remaining = computed(() => Math.max(0, maxTurns.value - usedTurns.value))

  function retryLoad() {
    if (sessionQuery.isError.value) void sessionQuery.refetch()
    else void messagesQuery.refetch()
  }

  /** 讀訊息失敗是因為開場翻譯：不顯示一般的錯誤畫面，改成「再試一次／載入原文」 */
  const translationFailed = computed(
    () =>
      !showOriginal.value &&
      !sessionQuery.isError.value &&
      messagesQuery.isError.value &&
      isOpeningTranslationError(messagesQuery.error.value),
  )
  /** 重新翻譯或載入原文中（失敗後重抓，isPending 不會變回 true，要看 isFetching） */
  const reloadingMessages = computed(() => messagesQuery.isFetching.value)
  function retryTranslation() {
    showOriginal.value = false
    void messagesQuery.refetch()
  }
  function loadOriginal() {
    showOriginal.value = true
    void messagesQuery.refetch()
  }

  /**
   * 對話結束：更新課程頁的活動狀態，確保報告開始產生，然後到個人報告頁。
   * 新的後端結束時就會自動開始產生報告；舊的後端要呼叫 startReport 才會開始。可以重複呼叫，不會重做。
   * animate：剛在這一頁結束的 → 先顯示結束分隔線、停 3 秒；打開時就已經結束的 → 直接跳。
   * 用 replace：按上一頁不會回到已經結束的對話頁。
   */
  function markFinished(animate = true) {
    if (ending.value) return
    void queryClient.invalidateQueries({ queryKey: courseKeys.topics(courseId.value) })
    void sessionsApi.startReport(sessionId.value).catch(() => undefined)
    if (!animate) {
      void router.replace(reportLink.value)
      return
    }
    ending.value = true
    const goToReport = () => void router.replace(reportLink.value)
    endingTimer = prefersReducedMotion()
      ? setTimeout(goToReport, ENDING_DELAY_MS)
      : setTimeout(() => playEndingTransition(goToReport), TRANSITION_AT_MS)
  }
  const endingText = computed(() =>
    endingReason.value === 'teacher_ended_stage2'
      ? t('chat.endingTeacher')
      : endingReason.value === 'turn_limit'
        ? t('chat.endingTurnLimit')
        : endingReason.value === 'student_requested_stop'
          ? t('chat.endingEarly')
          : t('chat.endingGoal'),
  )

  // 3. 送出訊息、接收串流
  /** 輸入框的內容：送出時清空，送出失敗會放回去 */
  const draft = ref('')
  const sendError = ref('')
  /** 送出失敗時留著，重送同一則回答要用同一個 request_id */
  let pendingRequest: { text: string; id: string } | null = null

  async function send(text: string) {
    const id = sessionId.value
    if (!id || replying.value) return
    sending.value = true
    options.onBeforeSend?.()
    sendError.value = ''
    draft.value = ''
    const requestId = pendingRequest?.text === text ? pendingRequest.id : crypto.randomUUID()
    pendingRequest = { text, id: requestId }
    const stamp = Date.now()
    const now = new Date().toISOString()
    messages.value.push({
      message_id: `local-${stamp}`,
      sender: 'student',
      content: text,
      created_at: now,
    })
    messages.value.push({
      message_id: `reply-${stamp}`,
      sender: 'ai',
      content: '',
      created_at: now,
      pending: true,
      streaming: true,
    })
    // 拿 reactive 版本的物件來改，畫面才會跟著更新
    const reply = messages.value[messages.value.length - 1] as DisplayMessage
    // 收到的文字交給打字機，照穩定的速度一個字一個字顯示（減少動態效果時收到就顯示）
    const writer = createTypewriter(
      (shown) => {
        reply.content = shown
      },
      { instant: prefersReducedMotion() || !!options.instantReply?.() },
    )
    typer = writer

    // 用物件裝：TypeScript 不會把 callback 裡的賦值算進流程分析，直接用變數會被當成永遠是 undefined
    const result: { done?: StreamDone } = {}
    try {
      await streamMessage(id, text, requestId, {
        onProgress: (stage) => {
          reply.progress = stage
        },
        onChunk: (chunk) => {
          reply.pending = false
          reply.progress = undefined
          writer.push(chunk)
        },
        onDone: (done) => {
          result.done = done
        },
      })
      // 字全部打完才算這則回覆結束：朗讀按鈕、結束分隔線、達成目標視窗都等打字機
      await writer.drain()
      // 回覆打完才套用這一回合的結果：回合數、是否詢問結束都跟著文字一起更新
      if (result.done) {
        const done = result.done
        reply.message_id = done.message_id
        usedTurns.value = done.completed_turns
        if (done.session_status) status.value = done.session_status
        else if (done.is_completed) status.value = 'completed'
        endingReason.value = done.ending_reason ?? null
        awaitingConsent.value = status.value === 'open' && done.awaiting_end_consent
        canFinishEarly.value = !!done.can_finish_early
        if (done.goal_reached !== undefined) goalReached.value = done.goal_reached
      }
      reply.pending = false
      reply.progress = undefined
      reply.streaming = false
      pendingRequest = null
      if (finished.value) markFinished()
    } catch (err) {
      writer.stop()
      // 斷線或失敗：用後端的紀錄校準
      // - 回合數增加：回覆其實已經存好了
      // - 狀態變了：例如老師結束了對話（ended，回合數不變），或對話被關閉 → 照後端的狀態，不能再回答
      const fresh = await sessionsApi
        .messages(id, { original: showOriginal.value })
        .catch(() => null)
      if (
        fresh &&
        (fresh.completed_turns > usedTurns.value || fresh.session_status !== status.value)
      ) {
        pendingRequest = null
        if (fresh.session_status === 'completed' || fresh.session_status === 'ended') {
          // 先開始結束流程（顯示分隔線、3 秒後到報告頁），再換成後端的紀錄
          endingReason.value = fresh.ending_reason ?? null
          markFinished()
        }
        queryClient.setQueryData(sessionKeys.messages(id), fresh)
        return
      }
      messages.value = messages.value.filter((m) => !m.message_id.endsWith(`-${stamp}`))
      draft.value = text
      sendError.value = getApiErrorMessage(err, t('chat.noReply'))
    } finally {
      sending.value = false
    }
  }

  // 4. 達成目標：問學生要結束還是繼續。關掉視窗（Esc、點背景、按「繼續對話」）都算繼續
  // 技術債：「按過繼續」先記在瀏覽器（見函式說明），按過就不再自動跳出
  const declinedKey = computed(() => `chat:consent-declined:${sessionId.value}`)
  const consentDeclined = ref(false)
  watch(
    declinedKey,
    (key) => {
      try {
        consentDeclined.value = localStorage.getItem(key) === '1'
      } catch {
        consentDeclined.value = false
      }
    },
    { immediate: true },
  )
  function rememberDeclined() {
    consentDeclined.value = true
    try {
      localStorage.setItem(declinedKey.value, '1')
    } catch {
      // 瀏覽器不讓存就算了：最多只是之後又跳出一次
    }
  }
  /** 「導魷覺得心滿意足」視窗是否打開 */
  const consentOpen = ref(false)
  const consentError = ref('')
  function openConsent() {
    if (!canFinishEarly.value || finished.value || closed.value) return
    consentError.value = ''
    consentOpen.value = true
  }
  watch(
    [awaitingConsent, replying, consentDeclined, canFinishEarly],
    ([awaiting, busy, declined, eligible]) => {
      if (awaiting && !busy && !declined && eligible) openConsent()
    },
    { immediate: true },
  )
  type EndResult = Awaited<ReturnType<typeof sessionsApi.end>>
  function applyEnd(result: EndResult) {
    status.value = result.session_status
    endingReason.value = result.ending_reason ?? null
    awaitingConsent.value = false
    canFinishEarly.value = !!result.can_finish_early
    void queryClient.invalidateQueries({ queryKey: sessionKeys.messages(sessionId.value) })
  }
  /** 視窗裡按「結束對話」 */
  const endNow = useMutation({
    mutationFn: () => sessionsApi.end(sessionId.value, 'complete'),
    onSuccess: (result) => {
      consentOpen.value = false
      applyEnd(result)
      if (finished.value) markFinished()
    },
    onError: (err) => (consentError.value = getApiErrorMessage(err, t('chat.endFailed'))),
  })
  const keepGoing = useMutation({
    mutationFn: () => sessionsApi.end(sessionId.value, 'continue'),
    onSuccess: applyEnd,
    onError: (err) => (sendError.value = getApiErrorMessage(err, t('chat.continueFailed'))),
  })
  watch(consentOpen, (isOpen) => {
    // 學生沒選「結束」就關掉視窗 → 繼續對話，記下來之後不再自動跳出
    if (isOpen || endNow.isPending.value || finished.value || !canFinishEarly.value) return
    rememberDeclined()
    if (awaitingConsent.value) {
      awaitingConsent.value = false
      keepGoing.mutate()
    }
  })

  // 5. 提早結束：四項與核心問題皆有有效證據後才能用，先確認再送 finish
  /** 提早結束的確認視窗是否打開 */
  const finishOpen = ref(false)
  const finishError = ref('')
  /** 依後端當前證據判定顯示；曾經達成目標不繞過當前檢查 */
  const showFinishButton = computed(
    () => !!sessionId.value && canFinishEarly.value && !finished.value && !closed.value,
  )
  /** 「提早結束」按鈕：已經達成目標 → 打開「導魷覺得心滿意足」；還沒達成 → 提早結束的確認 */
  function onFinishButton() {
    if (!showFinishButton.value) return
    if (goalReached.value) openConsent()
    else {
      finishError.value = ''
      finishOpen.value = true
    }
  }
  const finishEarly = useMutation({
    mutationFn: () => sessionsApi.end(sessionId.value, 'finish'),
    onSuccess: (result) => {
      finishOpen.value = false
      applyEnd(result)
      if (finished.value) markFinished()
    },
    onError: (err) => (finishError.value = getApiErrorMessage(err, t('chat.finishEarlyFailed'))),
  })

  watch(canFinishEarly, (eligible) => {
    if (!eligible) {
      consentOpen.value = false
      finishOpen.value = false
    }
  })

  return {
    // 題目與載入狀態
    course,
    topic,
    sessionId,
    loading,
    loadError,
    retryLoad,
    // 開場訊息翻譯失敗：再試一次，或先看老師的原文
    translationFailed,
    showingOriginal,
    reloadingMessages,
    retryTranslation,
    loadOriginal,
    // 對話內容與回合
    messages,
    maxTurns,
    usedTurns,
    remaining,
    status,
    endingReason,
    goalReached,
    canFinishEarly,
    finished,
    closed,
    // 結束分隔線（停 3 秒後跳到報告頁）
    ending,
    endingText,
    // 送出
    draft,
    sendError,
    /** 回覆還沒結束（串流中、還在打字，或失敗後正在校準紀錄） */
    isStreaming: replying,
    send,
    // 達成目標視窗
    consentOpen,
    consentError,
    endNow,
    // 提早結束
    showFinishButton,
    onFinishButton,
    finishOpen,
    finishError,
    finishEarly,
  }
}
