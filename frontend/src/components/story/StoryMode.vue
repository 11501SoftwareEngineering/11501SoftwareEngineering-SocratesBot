<script setup lang="ts">
/**
 * 沉浸模式的對話畫面（design-lab 12 號「5 組合版」）：海底遺跡舞台＋導魷 Live2D 立繪＋下方字幕＋小魷查詢小幫手。
 * 取代聊天畫面的訊息列表和輸入列；剩餘回合、提早結束、各種視窗還是 ChatView 那邊共用的，
 * 對話的資料和流程也都是 useDialogueSession 的，這裡只負責「怎麼演出來」。
 *
 * 字幕區由上到下：
 *   - 上一句（淡淡的一行）：讓學生記得剛剛在聊什麼
 *   - 現在這一句（大字、打字機、放不下就分頁 ▾）
 *   - 輸入框：導魷這句話顯示完才出現，四周跟著變暗；Enter 送出、Shift+Enter 換行（手機用送出鈕）
 *   學生剛送出、導魷還沒回時，現在這一句是學生自己的回答，下面顯示「導魷在想…」，表情是思考。
 *
 * 在舞台上用滑鼠滾輪往回看（原地捲動）：往上捲一格，上一句移到現在這句的位置亮起來，原本這句往下變暗，
 * 再上一句補到上面。學生一開始打字、導魷講新的一句、按 Esc 就跳回最新。
 *
 * 右上角 ☰（StoryMenu）收著「紀錄」「縮小／全螢幕」和 #toolbar 的按鈕，滑鼠移上去或點一下展開。
 * 「紀錄」（v-model:log-open）：右邊打開透明的對話紀錄（StoryLog），導魷、字幕、小魷往左讓出位置，
 * 字幕上面淡淡的上一句先收起來（紀錄裡就有）。
 *
 * 小魷：選取字幕裡的文字會跳出「問小魷」按鈕；輪到學生回答、輸入框空著 20 秒，小魷會亮一下提醒。
 *
 * v-model:fullscreen：舞台搬到 <body> 底下、鋪滿整個視窗，頁面不能捲動，直到離開沉浸模式。
 * 這時頁面的標題列被蓋住，所以左上角顯示題目名稱，#toolbar 放提早結束、離開沉浸；
 * 送出失敗等錯誤用 error 顯示在字幕上面。各種確認視窗的層級比舞台高，照常蓋在上面。
 */
import { computed, nextTick, onBeforeUnmount, ref, useTemplateRef, watch, watchEffect } from 'vue'
import { useEventListener, useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { MicIcon, SendIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { useAutoGrow } from '@/composables/useAutoGrow'
import type { DisplayMessage } from '@/composables/useDialogueSession'
import SquidHelper from './SquidHelper.vue'
import StoryDialogue from './StoryDialogue.vue'
import StoryLog from './StoryLog.vue'
import StoryMenu from './StoryMenu.vue'
import { pickExpression } from './storyExpression'
import { completedPrefix } from './storyPaging'
import StorySprite from './StorySprite.vue'
import StoryStage from './StoryStage.vue'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    messages: DisplayMessage[]
    isStreaming: boolean
    ending: boolean
    endingText: string
    goalReached: boolean
    remaining: number
    maxTurns: number
    studentName: string
    /** 查詢小幫手用；還沒有對話 id 時不顯示小魷 */
    sessionId?: string
    /** 可以回答（對話還沒結束、沒關閉） */
    canInput?: boolean
    disabled?: boolean
    showMic?: boolean
    recording?: boolean
    /** 全螢幕時左上角顯示的題目名稱 */
    title?: string
    /** 錯誤訊息（送出失敗、語音輸入失敗），顯示在字幕上面 */
    error?: string
    /** 連續對話中（按了麥克風、還沒再按一次）：麥克風按鈕亮著；導魷在回答或在唸時也算 */
    voiceOn?: boolean
    /** 連續對話的自動送出倒數：0 表示沒有倒數；換數字就重新開始（輸入框的底線從滿慢慢縮短） */
    countdown?: number
    /** 倒數條跑多久（毫秒） */
    countdownMs?: number
  }>(),
  {
    sessionId: '',
    canInput: true,
    disabled: false,
    showMic: false,
    recording: false,
    voiceOn: false,
    title: '',
    error: '',
    countdown: 0,
    countdownMs: 1200,
  },
)
const emit = defineEmits<{ send: [text: string]; mic: []; interrupt: [] }>()
const draft = defineModel<string>('draft', { default: '' })
/** 鋪滿整個視窗；false＝頁面裡的一塊 */
const fullscreen = defineModel<boolean>('fullscreen', { default: false })
/** 右邊的對話紀錄打開了 */
const logOpen = defineModel<boolean>('logOpen', { default: false })

/** 輸入框空著多久算卡住（小魷亮一下） */
const STUCK_MS = 20_000
/** 後端一則回答最多 6000 字 */
const MAX_LENGTH = 6000

interface Entry {
  key: string
  speaker: 'ai' | 'student'
  text: string
}
interface Line extends Entry {
  /** 這句話還在串流中（文字還會變長） */
  streaming: boolean
  speakId: string
}

function nameOf(speaker: 'ai' | 'student') {
  return speaker === 'ai' ? t('common.ai') : props.studentName
}

/** 已經有內容的訊息（還在等的空白回覆不算） */
const entries = computed<Entry[]>(() =>
  props.messages
    .map((m, i) => ({ key: `${m.sender}-${i}`, speaker: m.sender, text: m.content }))
    .filter((e) => e.text),
)

const last = computed(() => props.messages[props.messages.length - 1])
/** 正在等導魷回覆 */
const waiting = computed(
  () =>
    !props.ending &&
    (props.isStreaming || last.value?.sender === 'student' || !!last.value?.pending),
)
const lastStudentText = computed(() => {
  for (let i = props.messages.length - 1; i >= 0; i--) {
    const m = props.messages[i]!
    if (m.sender === 'student') return m.content
  }
  return null
})
/** 剛達成目標：從達成那一刻到學生再回答一次為止，導魷開心 */
const celebrating = ref(false)
watch(
  () => props.goalReached,
  (reached, before) => {
    if (reached && !before) celebrating.value = true
  },
)
const studentCount = computed(() => props.messages.filter((m) => m.sender === 'student').length)
watch(studentCount, (count, before) => {
  if (count > before) celebrating.value = false
})

/** 反應表情（開心、嘟嘴、無奈）在這一句打完後演多久，之後回到正常 */
const REACTION_MS = 4000
const settled = ref(false)
let settleTimer: ReturnType<typeof setTimeout> | undefined

const expression = computed(() =>
  pickExpression({
    waiting: waiting.value,
    settled: settled.value,
    goalReached: celebrating.value,
    remaining: props.remaining,
    maxTurns: props.maxTurns,
    lastStudentText: lastStudentText.value,
  }),
)

/** 現在這一句，以及它在 messages 裡的位置（用來找上一句） */
const current = computed<{ line: Line; index: number }>(() => {
  const empty = { key: 'empty', speaker: 'ai' as const, text: '', streaming: false, speakId: '' }
  if (props.ending)
    return {
      line: { ...empty, key: 'ending', text: props.endingText },
      index: props.messages.length,
    }
  const index = props.messages.length - 1
  const message = props.messages[index]
  if (!message) return { line: empty, index: 0 }
  const student = (i: number): Line => ({
    key: `s-${i}`,
    speaker: 'student',
    text: props.messages[i]!.content,
    streaming: false,
    speakId: '',
  })
  if (message.sender === 'student') return { line: student(index), index }
  // 導魷的回覆還沒有第一個完整句子：先繼續顯示學生的回答
  const previous = props.messages[index - 1]
  if (
    props.isStreaming &&
    previous?.sender === 'student' &&
    (message.pending || completedPrefix(message.content) === '')
  )
    return { line: student(index - 1), index: index - 1 }
  return {
    line: {
      key: `a-${index}`,
      speaker: 'ai',
      text: message.content,
      streaming: props.isStreaming,
      speakId: message.message_id,
    },
    index,
  }
})
const line = computed(() => current.value.line)
/** 上一句：現在這一句前面最近一則有內容的訊息 */
const previousLine = computed<Entry | null>(() => {
  for (let i = current.value.index - 1; i >= 0; i--) {
    const m = props.messages[i]!
    if (m.content) return { key: `${m.sender}-${i}`, speaker: m.sender, text: m.content }
  }
  return null
})

/** 現在這一句整句顯示完了（最後一頁打完）；換句子時重來 */
const lineDone = ref(false)
watch(
  () => line.value.key,
  () => {
    lineDone.value = false
    settled.value = false
    clearTimeout(settleTimer)
  },
)
watch(lineDone, (done) => {
  clearTimeout(settleTimer)
  if (done) settleTimer = setTimeout(() => (settled.value = true), REACTION_MS)
})
onBeforeUnmount(() => clearTimeout(settleTimer))

// ---------- 原地捲動往回看 ----------
/** 往回看到第幾句（entries 的位置）；-1 是在看最新的 */
const browseAt = ref(-1)
const browsing = computed(() => browseAt.value >= 0)
const browseView = computed(() => {
  const i = browseAt.value
  return {
    prev: entries.value[i - 1] ?? null,
    now: entries.value[i]!,
    after: entries.value[i + 1] ?? null,
  }
})
/** 換句時的方向：往上捲時新的一句從上面滑下來，往下捲時從下面上來 */
const browseDir = ref<'up' | 'down'>('up')
function toLatest() {
  browseAt.value = -1
}

let wheelAcc = 0
let lastStep = 0
function onWheel(event: WheelEvent) {
  if ((event.target as HTMLElement | null)?.closest('.squid-helper, .story-log')) return
  if (entries.value.length < 2) return
  const liveIndex = entries.value.length - 1
  const from = browsing.value ? browseAt.value : liveIndex
  const goingUp = event.deltaY < 0
  // 已經在最舊／最新那一句：不攔，讓頁面照常捲
  if ((goingUp && from === 0) || (!goingUp && !browsing.value)) return
  event.preventDefault()
  // 觸控板一次會送很多小的滾動：累積到一定量、隔一小段時間才走一句
  wheelAcc += event.deltaY
  const now = performance.now()
  if (Math.abs(wheelAcc) < 40 || now - lastStep < 200) return
  lastStep = now
  const to = Math.max(0, Math.min(liveIndex, from + (wheelAcc < 0 ? -1 : 1)))
  wheelAcc = 0
  browseDir.value = to < from ? 'up' : 'down'
  browseAt.value = to >= liveIndex ? -1 : to
}

// 學生一開始打字、有新的一句、按 Esc：跳回最新
watch(draft, toLatest)
watch(() => entries.value.length, toLatest)
watch(waiting, toLatest)
useEventListener(window, 'keydown', (event: KeyboardEvent) => {
  if (event.key === 'Escape' && browsing.value) toLatest()
})

// ---------- 輸入 ----------
const asking = computed(
  () =>
    props.canInput &&
    !props.ending &&
    !waiting.value &&
    line.value.speaker === 'ai' &&
    lineDone.value,
)
/** 麥克風按鈕亮著 */
const micOn = computed(() => props.recording || props.voiceOn)
const outOfRounds = computed(() => props.maxTurns > 0 && props.remaining <= 0)
const canSend = computed(
  () => !!draft.value.trim() && !props.isStreaming && !props.disabled && !outOfRounds.value,
)
const isTouch = useMediaQuery('(pointer: coarse)')
const textarea = useTemplateRef<HTMLTextAreaElement>('textarea')

function send() {
  if (!canSend.value) return
  emit('send', draft.value.trim())
}
function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || isTouch.value) return
  // 輸入法選字中（keyCode 229 是 Safari 的情況）
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  send()
}
// 回答變長時自動長高，超過三行才捲動
useAutoGrow(textarea, draft, () => props.recording)
// 輸入框出現時直接可以打字；觸控裝置不自動聚焦，不然會直接跳出鍵盤
watch(asking, (on) => {
  if (on && !isTouch.value) void nextTick(() => textarea.value?.focus({ preventScroll: true }))
})

// ---------- 小魷 ----------
const helper = useTemplateRef<InstanceType<typeof SquidHelper>>('helper')
/** 輪到學生回答、輸入框空著 STUCK_MS：小魷亮一下 */
const stuck = ref(false)
let stuckTimer: ReturnType<typeof setTimeout> | undefined
watch(
  [asking, () => !draft.value.trim()],
  ([isAsking, empty]) => {
    clearTimeout(stuckTimer)
    stuck.value = false
    if (isAsking && empty) stuckTimer = setTimeout(() => (stuck.value = true), STUCK_MS)
  },
  { immediate: true },
)
onBeforeUnmount(() => clearTimeout(stuckTimer))

/** 選取字幕裡的文字 →「問小魷」按鈕 */
const stageEl = useTemplateRef<HTMLElement>('stageEl')
const pick = ref<{ text: string; x: number; y: number } | null>(null)
function onMouseUp() {
  if (!props.sessionId) return
  const selection = getSelection()
  const text = selection?.toString().trim() ?? ''
  if (!selection || !text || !stageEl.value) {
    pick.value = null
    return
  }
  const r = selection.getRangeAt(0).getBoundingClientRect()
  const s = stageEl.value.getBoundingClientRect()
  pick.value = { text, x: r.left - s.left + r.width / 2, y: r.top - s.top }
}
useEventListener(document, 'mousedown', (event: MouseEvent) => {
  if (!(event.target as HTMLElement | null)?.closest('.story-pick')) pick.value = null
})
function askPicked() {
  if (!pick.value) return
  helper.value?.open(pick.value.text)
  pick.value = null
  getSelection()?.removeAllRanges()
}

const log = useTemplateRef<InstanceType<typeof StoryLog>>('log')
watch(fullscreen, () => void nextTick(() => log.value?.toEnd()))
/** 紀錄裡的句子：到字幕那一句之前為止 */
const logEntries = computed(() =>
  props.messages
    .slice(0, current.value.index)
    .map((m, i) => ({
      key: `${m.sender}-${i}`,
      speaker: m.sender,
      name: nameOf(m.sender),
      text: m.content,
      speakId: m.message_id,
    }))
    .filter((e) => e.text),
)

// 全螢幕時後面的頁面不能捲動
watchEffect((onCleanup) => {
  if (!fullscreen.value) return
  const root = document.documentElement
  const before = root.style.overflow
  root.style.overflow = 'hidden'
  onCleanup(() => (root.style.overflow = before))
})
</script>

<template>
  <Teleport to="body" :disabled="!fullscreen">
    <div
      ref="stageEl"
      :class="[fullscreen ? 'story-full fixed inset-0 z-40' : 'relative', { 'log-open': logOpen }]"
      @wheel="onWheel"
    >
      <StoryStage :asking="asking && !browsing" :full="fullscreen">
        <!-- 立繪：水平置中、比舞台高一點，頭在上方、下半身延伸到字幕後面 -->
        <div class="story-figure pointer-events-none absolute inset-x-0 top-[-14%] h-[128%]">
          <StorySprite :expression="expression" />
        </div>

        <template #front>
          <div class="absolute top-3 left-3 z-10 flex min-w-0 items-center gap-2">
            <h2 v-if="fullscreen && title" class="story-chip story-title">{{ title }}</h2>
            <span v-if="maxTurns" class="story-chip">{{
              t('story.remainingTurns', { n: remaining })
            }}</span>
          </div>
          <StoryMenu class="absolute top-0 right-0 z-10">
            <Button
              size="sm"
              :variant="logOpen ? 'default' : 'secondary'"
              :aria-pressed="logOpen"
              @click="logOpen = !logOpen"
              >{{ t('story.backlog') }}</Button
            >
            <Button size="sm" variant="secondary" @click="fullscreen = !fullscreen">{{
              fullscreen ? t('story.shrink') : t('story.enlarge')
            }}</Button>
            <slot name="toolbar" />
          </StoryMenu>

          <StoryLog v-if="logOpen" ref="log" :entries="logEntries" @mouseup="onMouseUp" />

          <p v-if="error" class="story-error" role="alert">{{ error }}</p>
          <p v-if="browsing" class="story-chip story-browse" role="status">
            {{ t('story.browsing', { n: browseAt + 1, total: entries.length }) }}
          </p>

          <div class="story-box" :class="{ browsing }" @mouseup="onMouseUp">
            <!-- 往回看 -->
            <template v-if="browsing">
              <p class="story-prev" :class="browseView.prev?.speaker">
                <template v-if="browseView.prev">
                  <span class="who">{{ nameOf(browseView.prev.speaker) }}</span>{{
                    browseView.prev.text
                  }}
                </template>
              </p>
              <p
                :key="browseView.now.key"
                class="story-now"
                :class="[browseView.now.speaker, `from-${browseDir}`]"
              >
                <span class="who">{{ nameOf(browseView.now.speaker) }}</span><span class="say">{{
                  browseView.now.text
                }}</span>
              </p>
              <p
                v-if="browseView.after"
                class="story-prev story-after"
                :class="browseView.after.speaker"
              >
                <span class="who">{{ nameOf(browseView.after.speaker) }}</span>{{
                  browseView.after.text
                }}
              </p>
            </template>

            <!-- 最新：往回看時只是藏起來，不拆掉，回來時這句話不會重打一次 -->
            <div v-show="!browsing" class="story-live">
              <p v-if="!logOpen" class="story-prev" :class="previousLine?.speaker">
                <template v-if="previousLine">
                  <span class="who">{{ nameOf(previousLine.speaker) }}</span>{{ previousLine.text }}
                </template>
              </p>
              <StoryDialogue
                :key="line.key"
                :speaker="line.speaker"
                :name="nameOf(line.speaker)"
                :text="line.text"
                :streaming="line.streaming"
                :instant="line.speaker === 'student'"
                :paged="line.speaker === 'ai'"
                :speakable="line.speaker === 'ai' && !ending"
                :speak-id="line.speakId"
                @done="lineDone = true"
              />
              <p v-if="waiting" class="story-thinking" role="status">
                {{ t('story.thinking')
                }}<span class="dots" aria-hidden="true"><i /><i /><i /></span>
              </p>
            </div>

            <form
              v-if="asking || micOn || (browsing && canInput && !waiting)"
              class="story-input"
              @submit.prevent="send"
            >
              <button
                v-if="showMic"
                type="button"
                class="story-icon"
                :title="micOn ? t('chat.stopVoice') : t('chat.voiceHint')"
                :aria-label="micOn ? t('chat.stopVoice') : t('chat.voice')"
                :aria-pressed="micOn"
                :disabled="disabled || outOfRounds"
                :class="micOn && ['mic-on', recording && 'recording']"
                @click="emit('mic')"
              >
                <MicIcon class="size-4" />
              </button>
              <textarea
                ref="textarea"
                class="slim-scroll"
                v-model="draft"
                rows="1"
                :maxlength="MAX_LENGTH"
                :aria-label="t('chat.inputLabel')"
                :placeholder="
                  outOfRounds
                    ? t('chat.outOfTurns')
                    : recording
                      ? t('chat.listening')
                      : t('story.placeholder')
                "
                :disabled="disabled || outOfRounds"
                :readonly="recording"
                enterkeyhint="send"
                @keydown="onKeydown"
                @pointerdown="(recording || countdown) && emit('interrupt')"
              />
              <button
                type="submit"
                class="story-icon"
                :aria-label="t('chat.send')"
                :disabled="!canSend"
              >
                <SendIcon class="size-4" />
              </button>
              <span
                v-if="countdown"
                :key="countdown"
                data-auto-send
                class="story-auto-send"
                :style="{ animationDuration: `${countdownMs}ms` }"
                aria-hidden="true"
              />
              <span v-if="countdown" class="sr-only" role="status">{{
                t('chat.autoSending')
              }}</span>
            </form>
            <p v-if="asking && !browsing" class="story-hint" aria-hidden="true">
              {{ isTouch ? t('story.hintTouch') : t('story.hint') }}
            </p>
          </div>

          <button
            v-if="pick"
            type="button"
            class="story-pick"
            :style="{ left: `${pick.x}px`, top: `${pick.y}px` }"
            @click="askPicked"
          >
            {{ t('story.helper.askSelection') }}
          </button>

          <SquidHelper v-if="sessionId" ref="helper" :session-id="sessionId" :stuck="stuck" />
        </template>
      </StoryStage>
    </div>
  </Teleport>
</template>

<style scoped>
.story-live {
  display: contents;
}
/* 紀錄打開時，其他東西都讓出右邊這麼寬 */
.log-open {
  --story-log: max(31cqw, 230px);
}
.story-figure,
.story-box {
  transition:
    left 0.35s ease-out,
    right 0.35s ease-out;
}
.log-open .story-figure {
  right: var(--story-log);
}
.log-open .squid-helper {
  right: var(--story-log);
}
.story-full {
  padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)
    env(safe-area-inset-left);
  background: #030c12;
}
.story-title {
  overflow: hidden;
  max-width: 40cqw;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.story-error {
  position: absolute;
  bottom: 30%;
  left: 50%;
  z-index: 10;
  max-width: 70%;
  transform: translateX(-50%);
  border-radius: 0.6em;
  padding: 0.4em 1em;
  background: rgb(120 30 30 / 0.85);
  color: #fff;
  font-size: max(13px, 1.1cqw);
}
.story-chip {
  padding: 0.2em 0.9em;
  border-radius: 999px;
  background: rgb(0 0 0 / 0.35);
  color: rgb(243 239 230 / 0.85);
  font-size: max(12px, 0.95cqw);
}
.story-browse {
  position: absolute;
  top: 3%;
  left: 50%;
  transform: translateX(-50%);
  z-index: 10;
  white-space: nowrap;
}
.story-box {
  position: absolute;
  left: 14%;
  right: 14%;
  bottom: 6%;
  z-index: 5;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.8cqw;
  text-align: center;
}
/* 右邊多留小魷的位置 */
.log-open .story-box {
  left: 4%;
  right: calc(var(--story-log) + max(64px, 9cqw));
}
/* 上一句（以及往回看時，原本這句往下變暗） */
.story-prev {
  display: -webkit-box;
  -webkit-line-clamp: 1;
  -webkit-box-orient: vertical;
  overflow: hidden;
  min-height: 1.6em;
  max-width: 100%;
  font-size: max(13px, 1.2cqw);
  line-height: 1.6;
  color: rgb(243 239 230 / 0.62);
  text-shadow:
    0 0 0.4cqw #000,
    0 0 0.8cqw #000;
}
.story-after {
  color: rgb(243 239 230 / 0.4);
}
.who {
  margin-right: 0.6cqw;
  font-size: 0.75em;
  letter-spacing: 0.3em;
  color: rgb(210 158 151 / 0.7);
}
.student .who {
  color: rgb(142 184 177 / 0.7);
}
.story-now {
  max-height: 9.6em;
  overflow-y: auto;
  font-size: max(17px, 1.8cqw);
  line-height: 1.6;
  color: #f7f3ea;
  white-space: pre-line;
  overflow-wrap: anywhere;
  text-shadow:
    0 0 0.4cqw #000,
    0 0.15cqw 0.6cqw #000;
  animation: story-from-up 0.32s ease-out;
}
.story-now.from-down {
  animation-name: story-from-down;
}
.story-now .who {
  font-size: 0.67em;
  color: #d29e97;
}
.story-now.student .who {
  color: #8eb8b1;
}
.story-now.student .say {
  color: #d8ece8;
}
@keyframes story-from-up {
  from {
    opacity: 0.3;
    transform: translateY(-1.6cqw);
  }
}
@keyframes story-from-down {
  from {
    opacity: 0.3;
    transform: translateY(1.6cqw);
  }
}
.story-thinking {
  font-size: max(13px, 1.1cqw);
  color: rgb(243 239 230 / 0.7);
  text-shadow: 0 0 0.4cqw #000;
}
.dots {
  display: inline-flex;
  gap: 3px;
  margin-left: 0.4em;
}
.dots i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
  animation: story-dot 1s ease-in-out infinite;
}
.dots i:nth-child(2) {
  animation-delay: 0.15s;
}
.dots i:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes story-dot {
  50% {
    transform: translateY(-4px);
    opacity: 0.4;
  }
}
/* 輸入框：字幕下面一條線，回答變長時自動長高，最多約三行 */
.story-input {
  position: relative;
  display: flex;
  align-items: flex-end;
  gap: 0.6em;
  width: min(60%, 640px);
  min-width: 280px;
  border-bottom: 1px solid rgb(255 255 255 / 0.55);
  animation: story-input-in 0.4s ease-out;
  transition: opacity 0.3s;
}
.browsing .story-input {
  opacity: 0.45;
}
.story-input:focus-within {
  border-bottom-color: #fff;
}
.story-input textarea {
  flex: 1;
  min-width: 0;
  /* 三行（行高 1.6）加上下內距 */
  max-height: 5.4em;
  padding: 0.3em 0;
  border: 0;
  outline: 0;
  resize: none;
  background: transparent;
  color: #fff;
  text-align: center;
  font: inherit;
  font-size: max(15px, 1.5cqw);
  line-height: 1.6;
  text-shadow: 0 0.15cqw 0.5cqw #000;
}
.story-input textarea::placeholder {
  color: rgb(255 255 255 / 0.45);
}
.story-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 2em;
  height: 2em;
  margin-bottom: 0.25em;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: rgb(255 255 255 / 0.85);
  cursor: pointer;
}
.story-icon:hover:not(:disabled) {
  background: rgb(255 255 255 / 0.12);
}
.story-icon:focus-visible {
  outline: 2px solid #fff;
}
.story-icon:disabled {
  opacity: 0.35;
  cursor: default;
}
/* 連續對話中：Figma 點綴色（跟一般模式的麥克風一樣） */
.story-icon.mic-on {
  background: hsl(var(--destructive));
  color: #fff;
}
/* 連續對話的自動送出倒數：輸入框底線上一條亮線從滿慢慢縮短，縮完就送出 */
.story-auto-send {
  position: absolute;
  left: 0;
  right: 0;
  bottom: -2px;
  height: 3px;
  border-radius: 2px;
  background: #bfe3dc;
  box-shadow: 0 0 8px rgb(191 227 220 / 0.9);
  transform-origin: left;
  pointer-events: none;
}
@media (prefers-reduced-motion: no-preference) {
  .story-auto-send {
    animation: story-auto-send linear forwards;
  }
}
@keyframes story-auto-send {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}
@keyframes story-input-in {
  from {
    opacity: 0;
    transform: translateY(0.6cqw);
  }
}
.story-hint {
  font-size: max(11px, 0.85cqw);
  color: rgb(255 255 255 / 0.55);
  text-shadow: 0 1px 3px #000;
}
.story-pick {
  position: absolute;
  z-index: 10;
  padding: 0.25em 0.9em;
  border: 0;
  border-radius: 999px;
  background: #8eb8b1;
  color: #fff;
  font-size: max(12px, 1cqw);
  box-shadow: 0 0.4cqw 1cqw rgb(0 0 0 / 0.35);
  cursor: pointer;
  transform: translate(-50%, -130%);
}
@media (prefers-reduced-motion: reduce) {
  .story-now,
  .story-input,
  .dots i {
    animation: none;
  }
}
</style>
