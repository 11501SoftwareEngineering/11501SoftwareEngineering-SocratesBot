<script setup lang="ts">
/**
 * 學生聊天頁旁邊的「查詢小幫手」（#309）。
 * - 看不懂對話裡的名詞、概念或句子時在這裡問：不用回合、不會寫進報告；AI 只負責解釋，不替學生回答
 * - 大螢幕放在對話右邊，可以邊回答邊查；小螢幕由 ChatView 決定成從下方滑出的面板
 * - ChatView 選取文字按「查詢」時呼叫 ask(question, quote)：自動帶入問題並送出
 * - 上一個查詢還沒回來時再呼叫 ask()：先放進輸入框，不會同時送兩個（後端同一段對話一次只處理一個）
 * - 送出失敗：問題放回輸入框；重送同一個問題沿用同一個 request_id，後端已經存好的回答會直接回傳
 * - 等待回答時跟對話的 ChatBubble（#355）一樣：跳動的「…」＋「小幫手正在查詢 · 5 秒」，文字有白色光澤掃過，
 *   秒數從 1 秒開始每秒更新，讓學生知道還在查、不是當機
 * API：GET／POST /sessions/{sessionId}/lookups（api/lookups.ts）
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import axios from 'axios'
import {
  LOOKUP_QUESTION_MAX,
  LOOKUP_QUOTE_MAX,
  lookupKeys,
  lookupsApi,
  type LookupHistory,
  type LookupMessage,
} from '@/api/lookups'
import AppBanner from '@/components/common/AppBanner.vue'
import { CloseRingIcon, RefreshIcon, SendIcon, SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { getApiErrorMessage } from '@/lib/utils'
import { cardClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    sessionId: string
    /** 對話已經結束或被關閉：只能看紀錄，不能再問 */
    disabled?: boolean
  }>(),
  { disabled: false },
)
const emit = defineEmits<{ close: [] }>()
const queryClient = useQueryClient()

interface DisplayLookup extends LookupMessage {
  pending?: boolean
}

/** 正在等 AI 回答 */
const asking = ref(false)
const messages = ref<DisplayLookup[]>([])
const remaining = ref<number | null>(null)
const canAsk = ref(true)

const historyQuery = useQuery({
  queryKey: computed(() => lookupKeys.list(props.sessionId)),
  queryFn: () => lookupsApi.list(props.sessionId),
  enabled: () => !!props.sessionId,
  retry: false,
  refetchOnWindowFocus: false,
})
watch(
  () => historyQuery.data.value,
  (data) => {
    // 查詢進行中不要被重新抓的資料蓋掉畫面上的「…」
    if (!data || asking.value) return
    messages.value = data.messages.map((m) => ({ ...m }))
    remaining.value = data.remaining
    canAsk.value = data.can_ask
  },
  { immediate: true },
)

// ---------- 等待回答的秒數（跟 ChatBubble 的算法一樣） ----------
/** 這次查詢已經等了幾秒：開始查詢時從 0 算起，查詢結束（成功或失敗）時歸零 */
const waitedSeconds = ref(0)
let waitStartedAt = 0
let waitTicker: ReturnType<typeof setInterval> | undefined

function stopWaitTicker() {
  clearInterval(waitTicker)
  waitTicker = undefined
  waitedSeconds.value = 0
}

watch(asking, (busy) => {
  stopWaitTicker()
  if (!busy) return
  waitStartedAt = Date.now()
  // 用實際經過的時間算，分頁在背景計時器變慢也不會少算
  waitTicker = setInterval(() => {
    waitedSeconds.value = Math.floor((Date.now() - waitStartedAt) / 1000)
  }, 500)
})
onBeforeUnmount(stopWaitTicker)

const blocked = computed(() => props.disabled || !canAsk.value)
const blockedText = computed(() =>
  !props.disabled && remaining.value === 0
    ? t('chat.lookup.limitReached')
    : t('chat.lookup.closed'),
)

// ---------- 送出 ----------
const draft = ref('')
/** 選取查詢的原文：送出失敗時跟著問題留在輸入框上方，重送時一起帶上 */
const draftQuote = ref<string | null>(null)
const error = ref('')
/** 送出失敗時留著，重送同一個問題要用同一個 request_id */
let pendingRequest: { text: string; quote: string | null; id: string } | null = null

const canSend = computed(
  () => !!draft.value.trim() && !asking.value && !blocked.value && !!props.sessionId,
)

/** 截字以「字元」為單位：用 slice 可能把 emoji 切成一半，後端會回 422 */
function cut(text: string, max: number) {
  return Array.from(text).slice(0, max).join('')
}

function cleanQuote(quote: string | null | undefined) {
  const text = (quote ?? '').replace(/\s+/g, ' ').trim()
  return text ? cut(text, LOOKUP_QUOTE_MAX) : null
}

async function ask(text: string, quote: string | null = null) {
  const content = cut(text.trim(), LOOKUP_QUESTION_MAX)
  const cleaned = cleanQuote(quote)
  if (!content || !props.sessionId || blocked.value) return
  if (asking.value) {
    draft.value = content
    draftQuote.value = cleaned
    return
  }
  error.value = ''
  draft.value = ''
  draftQuote.value = null
  asking.value = true
  const stamp = Date.now()
  // 從這裡開始都在 try 裡：任何一步出錯，finally 都會把 asking 改回來，視窗不會卡在「查詢中」
  try {
    const requestId =
      pendingRequest?.text === content && pendingRequest.quote === cleaned
        ? pendingRequest.id
        : crypto.randomUUID()
    pendingRequest = { text: content, quote: cleaned, id: requestId }
    const at = new Date().toISOString()
    messages.value.push(
      { message_id: `local-${stamp}`, sender: 'student', content, quote: cleaned, created_at: at },
      { message_id: `reply-${stamp}`, sender: 'ai', content: '', created_at: at, pending: true },
    )
    scrollToBottom()
    const result = await lookupsApi.ask(props.sessionId, {
      content,
      quote: cleaned,
      request_id: requestId,
    })
    pendingRequest = null
    // 重送時後端會回傳已經存好的同一組；畫面上已經有的話先拿掉，才不會出現兩次。
    // 不能只靠下面更新快取：快取內容沒變時 vue-query 不會通知，watch 不會重新整理畫面
    const added = new Set([result.question.message_id, result.answer.message_id])
    messages.value = [
      ...messages.value.filter(
        (m) => !m.message_id.endsWith(`-${stamp}`) && !added.has(m.message_id),
      ),
      result.question,
      result.answer,
    ]
    remaining.value = result.remaining
    if (result.remaining <= 0) canAsk.value = false
    // 把這一組加進快取，不要用畫面上的清單整個蓋掉：
    // 查詢途中才載入完的歷史紀錄（watch 在查詢中會略過）也要留著；重送拿回同一組時不要重複
    const key = lookupKeys.list(props.sessionId)
    if (queryClient.getQueryData<LookupHistory>(key)) {
      queryClient.setQueryData<LookupHistory>(key, (old) =>
        old
          ? {
              messages: [
                ...old.messages.filter((m) => !added.has(m.message_id)),
                result.question,
                result.answer,
              ],
              remaining: result.remaining,
              can_ask: old.can_ask && result.remaining > 0,
            }
          : old,
      )
    } else {
      // 歷史紀錄還沒載入成功：重抓一次，拿到完整的紀錄
      void queryClient.invalidateQueries({ queryKey: key })
    }
  } catch (err) {
    messages.value = messages.value.filter((m) => !m.message_id.endsWith(`-${stamp}`))
    draft.value = content
    draftQuote.value = cleaned
    error.value = getApiErrorMessage(err, t('chat.lookup.failed'))
    // 對話剛好結束、次數用完：照後端的狀態更新。
    // 逾時、斷線（沒有收到回應）：後端可能其實已經存好回答，重抓一次就看得到
    if (axios.isAxiosError(err) && (!err.response || err.response.status === 400)) {
      void nextTick(() => void historyQuery.refetch())
    }
  } finally {
    asking.value = false
    scrollToBottom()
  }
}
defineExpose({ ask })

function send() {
  if (!canSend.value) return
  void ask(draft.value, draftQuote.value)
}

// ---------- 輸入框：跟 ChatInput 一樣 Enter 送出、Shift+Enter 換行，輸入法選字時的 Enter 不算 ----------
const textarea = useTemplateRef<HTMLTextAreaElement>('textarea')
const isTouch = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || isTouch) return
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  send()
}
function resize() {
  const el = textarea.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${el.scrollHeight}px`
}
watch(draft, () => void nextTick(resize))
onMounted(resize)

// ---------- 捲動：新訊息出現時捲到最下面（只捲這個視窗，不動整頁） ----------
const list = useTemplateRef<HTMLElement>('list')
function scrollToBottom() {
  void nextTick(() => {
    const el = list.value
    if (el) el.scrollTop = el.scrollHeight
  })
}
watch(() => messages.value.length, scrollToBottom)
</script>

<template>
  <section
    :class="[cardClass, 'flex min-h-0 flex-col overflow-hidden']"
    :aria-label="t('chat.lookup.title')"
  >
    <header class="flex items-center gap-3 border-b border-border px-4 py-3">
      <h2 class="text-h2-title text-foreground">{{ t('chat.lookup.title') }}</h2>
      <span
        v-if="remaining !== null"
        class="ml-auto text-caption text-muted-foreground"
        aria-live="polite"
        >{{ t('chat.lookup.remaining', { n: remaining }) }}</span
      >
      <button
        type="button"
        class="flex size-8 shrink-0 items-center justify-center rounded-full outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50"
        :class="remaining === null && 'ml-auto'"
        :aria-label="t('chat.lookup.closeLabel')"
        @click="emit('close')"
      >
        <CloseRingIcon class="size-6" />
      </button>
    </header>

    <div ref="list" class="slim-scroll min-h-0 flex-1 overflow-y-auto px-4 py-3">
      <div
        v-if="historyQuery.isPending.value"
        class="flex justify-center py-6"
        role="status"
        :aria-label="t('common.loading')"
      >
        <SpinnerIcon class="animate-spin" />
      </div>
      <div
        v-else-if="historyQuery.isError.value && !messages.length"
        role="alert"
        class="flex flex-col items-center gap-3 py-6 text-center"
      >
        <p class="text-body text-foreground">{{ t('chat.lookup.loadError') }}</p>
        <Button
          variant="secondary"
          :disabled="historyQuery.isFetching.value"
          @click="historyQuery.refetch()"
        >
          {{ t('chat.lookup.retry') }}
          <RefreshIcon />
        </Button>
      </div>
      <p v-else-if="!messages.length" class="text-body text-muted-foreground">
        {{ t('chat.lookup.intro') }}
      </p>
      <ol
        v-else
        class="flex flex-col gap-3"
        :aria-label="t('chat.lookup.title')"
        aria-live="polite"
      >
        <li
          v-for="message in messages"
          :key="message.message_id"
          class="flex flex-col gap-1"
          :class="message.sender === 'student' ? 'items-end' : 'items-start'"
        >
          <span class="text-caption text-muted-foreground">{{
            message.sender === 'student' ? t('chat.lookup.you') : t('chat.lookup.assistant')
          }}</span>
          <div
            class="max-w-[92%] px-3 py-2 text-body whitespace-pre-line text-foreground [overflow-wrap:anywhere]"
            :class="
              message.sender === 'student'
                ? 'rounded-2xl rounded-tr bg-primary/80'
                : 'rounded-2xl rounded-tl bg-border'
            "
          >
            <blockquote
              v-if="message.quote"
              class="mb-1 line-clamp-3 border-l-2 border-foreground/30 pl-2 text-caption text-foreground/70"
            >
              {{ message.quote }}
            </blockquote>
            <span
              v-if="message.pending"
              class="inline-flex items-center gap-3 py-1.5 text-caption"
              role="status"
              :aria-label="t('chat.lookup.thinking')"
            >
              <span class="inline-flex shrink-0 gap-1" aria-hidden="true">
                <span
                  v-for="i in 3"
                  :key="i"
                  class="size-2 animate-bounce rounded-full bg-foreground/50"
                  :style="{ animationDelay: `${(i - 1) * 150}ms` }"
                />
              </span>
              <!-- 查詢視窗比對話窄：放不下時秒數換到下一行，不要把文字擠成一個字一行 -->
              <span class="inline-flex flex-wrap items-baseline gap-x-2">
                <span data-pending-label class="lookup-shimmer" aria-hidden="true">{{
                  t('chat.lookup.thinking')
                }}</span>
                <span
                  v-if="waitedSeconds >= 1"
                  data-pending-seconds
                  class="text-muted-foreground tabular-nums"
                  aria-hidden="true"
                  >· {{ t('chat.lookup.thinkingSeconds', { n: waitedSeconds }) }}</span
                >
              </span>
            </span>
            <template v-else>{{ message.content }}</template>
          </div>
        </li>
      </ol>
    </div>

    <div v-if="error" class="px-3 pb-2">
      <AppBanner type="error">{{ error }}</AppBanner>
    </div>

    <p
      v-if="blocked"
      class="border-t border-border px-4 py-3 text-center text-body text-muted-foreground"
    >
      {{ blockedText }}
    </p>
    <form v-else class="border-t border-border px-3 py-2" @submit.prevent="send">
      <div
        v-if="draftQuote"
        class="mb-2 flex items-start gap-2 rounded-lg bg-muted px-2 py-1 text-caption text-muted-foreground"
      >
        <span class="line-clamp-2 flex-1 border-l-2 border-foreground/30 pl-2">{{
          draftQuote
        }}</span>
        <button
          type="button"
          class="shrink-0 rounded-full outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
          :aria-label="t('common.remove')"
          @click="draftQuote = null"
        >
          <CloseRingIcon class="size-5" />
        </button>
      </div>
      <div
        class="flex items-end gap-2 rounded-2xl border border-secondary bg-card px-3 py-2 focus-within:ring-[3px] focus-within:ring-ring/50"
      >
        <textarea
          ref="textarea"
          v-model="draft"
          rows="1"
          :maxlength="LOOKUP_QUESTION_MAX"
          :aria-label="t('chat.lookup.inputLabel')"
          :placeholder="t('chat.lookup.placeholder')"
          :disabled="!sessionId"
          enterkeyhint="send"
          class="max-h-32 min-w-0 flex-1 resize-none self-center bg-transparent py-1 text-body text-foreground outline-none placeholder:text-foreground/50 disabled:cursor-not-allowed"
          @keydown="onKeydown"
        />
        <button
          type="submit"
          :aria-label="t('chat.lookup.send')"
          :disabled="!canSend"
          class="flex size-8 shrink-0 items-center justify-center rounded-full bg-secondary outline-none hover:brightness-[0.8] focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"
        >
          <SpinnerIcon v-if="asking" class="size-4 animate-spin" />
          <SendIcon v-else class="size-3.5" />
        </button>
      </div>
    </form>
  </section>
</template>

<style scoped>
/*
 * 等待回答時的「小幫手正在查詢」：白色的光澤從左到右慢慢掃過文字，不位移、不跳動。
 * 跟 #355 加在 main.css 的 .shimmer-text 一模一樣（底色用輔助文字色，亮部用卡片白；泡泡是米灰，白色掃過去看得出來）。
 * 先放在這裡是因為 #355 還沒合併；#355 合併後可以改用全站的 .shimmer-text，刪掉這一段。
 * 使用者設定減少動態效果時不掃動，只留一般的文字顏色。
 */
.lookup-shimmer {
  color: hsl(var(--muted-foreground));
}
@media (prefers-reduced-motion: no-preference) {
  .lookup-shimmer {
    background-image: linear-gradient(
      100deg,
      hsl(var(--muted-foreground)) 38%,
      hsl(var(--card)) 50%,
      hsl(var(--muted-foreground)) 62%
    );
    background-size: 250% 100%;
    background-clip: text;
    -webkit-background-clip: text;
    color: transparent;
    -webkit-text-fill-color: transparent;
    animation: lookup-shimmer-sweep 2.4s linear infinite;
  }
}
@keyframes lookup-shimmer-sweep {
  from {
    background-position: 100% 0;
  }
  to {
    background-position: -100% 0;
  }
}
</style>
