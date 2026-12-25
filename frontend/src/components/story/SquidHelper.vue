<script setup lang="ts">
/**
 * 沉浸模式的「小魷」查詢小幫手（design-lab 12 號「小魷：科技版」，參考 09 號小魷原型）。
 * 串接查詢 API（GET／POST /sessions/{sessionId}/lookups，docs/查詢小幫手API.md）：
 * 查詢不算回合、不進報告，小魷只解釋、不替學生回答；每段對話最多 30 次。
 *
 * 畫面：
 *   - 小魷住在舞台右下角的泡泡裡。平常暗一點、小一點，不跟導魷搶注意力；滑過、聚焦、打開時亮起來變大
 *   - 卡住提醒：外層把 stuck 設成 true（輪到學生回答、輸入框空著一段時間），小魷亮一下並跳出提示 5 秒
 *   - 點小魷：資訊框從泡泡往左拉出來（只有上下兩條邊，像任務列），有一條線連到泡泡；輸入在資訊框裡
 *   - 回答跳到小魷頭上（全息投影，從一條線打開，下面有光束照到泡泡）
 *   - open(quote) 給外層用：學生在對話裡選取文字按「問小魷」時，打開資訊框並帶入引用
 *
 * 送出失敗（斷線、逾時、502／503）時把問題放回輸入框；問題和引用都沒改就沿用同一個 request_id 重送，
 * 後端已經存好的回答會直接回傳，不會多扣一次。
 * 「減少動態效果」：不浮動、不閃、投影直接出現。
 *
 * 用法：
 *   <SquidHelper ref="helper" :session-id="sessionId" :stuck="stuck" />
 *   helper.value?.open('公平')
 */
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { onKeyStroke } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import SquidMascot from '@/components/common/SquidMascot.vue'
import {
  LOOKUP_QUESTION_MAX,
  LOOKUP_QUOTE_MAX,
  type LookupHistory,
  lookupKeys,
  lookupsApi,
} from '@/api/lookups'
import { getApiErrorMessage } from '@/lib/utils'

const props = withDefaults(defineProps<{ sessionId: string; stuck?: boolean }>(), {
  stuck: false,
})

const { t } = useI18n()
const queryClient = useQueryClient()

const open = ref(false)
const awake = ref(false)
const input = ref('')
const quote = ref('')
const asking = ref(false)
/** 頭上投影顯示的那一組問答；error 時 answer 是錯誤訊息 */
const shown = ref<{ question: string; quote: string; answer: string; error: boolean } | null>(null)
const holoOpen = ref(false)
/** 上一次送出失敗的問題：問題和引用都沒改就沿用同一個 request_id */
let failed: { content: string; quote: string; requestId: string } | null = null

const history = useQuery({
  queryKey: computed(() => lookupKeys.list(props.sessionId)),
  queryFn: () => lookupsApi.list(props.sessionId),
  enabled: () => !!props.sessionId && open.value,
})
const remaining = computed(() => history.data.value?.remaining)
const canAsk = computed(() => history.data.value?.can_ask ?? true)
const closedText = computed(() =>
  history.data.value && !history.data.value.can_ask
    ? history.data.value.remaining === 0
      ? t('story.helper.limit')
      : t('story.helper.closed')
    : '',
)

const field = useTemplateRef<HTMLInputElement>('field')

function setOpen(value: boolean) {
  open.value = value
  if (value) {
    awake.value = false
    void nextTick(() => field.value?.focus())
  } else {
    holoOpen.value = false
  }
}

/** 引用：後端會把連續空白合併成一個，長度是在合併前檢查的，所以先合併再截 */
function cleanQuote(text: string) {
  return Array.from(text.replace(/\s+/g, ' ').trim()).slice(0, LOOKUP_QUOTE_MAX).join('')
}

function openWith(selected = '') {
  const q = cleanQuote(selected)
  quote.value = q
  if (q) {
    input.value =
      Array.from(q).length <= 40
        ? t('story.helper.termQuestion', { label: q })
        : t('story.helper.passageQuestion')
  }
  setOpen(true)
}

async function ask() {
  const content = input.value.trim()
  if (!content || asking.value || !canAsk.value || !props.sessionId) return
  const q = quote.value
  const requestId =
    failed && failed.content === content && failed.quote === q
      ? failed.requestId
      : crypto.randomUUID()
  asking.value = true
  shown.value = { question: content, quote: q, answer: '', error: false }
  holoOpen.value = true
  input.value = ''
  quote.value = ''
  try {
    const res = await lookupsApi.ask(props.sessionId, {
      content,
      quote: q || null,
      request_id: requestId,
    })
    failed = null
    shown.value = { question: content, quote: q, answer: res.answer.content, error: false }
    queryClient.setQueryData<LookupHistory>(lookupKeys.list(props.sessionId), (old) => ({
      messages: [...(old?.messages ?? []), res.question, res.answer],
      remaining: res.remaining,
      can_ask: res.remaining > 0 && (old?.can_ask ?? true),
    }))
  } catch (error) {
    failed = { content, quote: q, requestId }
    shown.value = {
      question: content,
      quote: q,
      answer: getApiErrorMessage(error, t('story.helper.failed')),
      error: true,
    }
    // 問題放回輸入框，讓學生重送
    input.value = content
    quote.value = q
    // 對話結束、次數用完：重抓一次，輸入框才會關起來
    void history.refetch()
  } finally {
    asking.value = false
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing) return
  event.preventDefault()
  void ask()
}

onKeyStroke('Escape', () => {
  if (open.value) setOpen(false)
})

// 卡住提醒：亮一下、跳出提示 5 秒
let awakeTimer: ReturnType<typeof setTimeout> | undefined
watch(
  () => props.stuck,
  (stuck) => {
    clearTimeout(awakeTimer)
    if (!stuck || open.value) {
      awake.value = false
      return
    }
    awake.value = true
    awakeTimer = setTimeout(() => (awake.value = false), 5000)
  },
)

defineExpose({ open: openWith })
</script>

<template>
  <div class="squid-helper" :class="{ open, awake }">
    <!-- 回答跳到小魷頭上 -->
    <div
      v-if="holoOpen && shown"
      class="holo slim-scroll"
      :class="{ error: shown.error }"
      aria-live="polite"
    >
      <button
        type="button"
        class="holo-x"
        :aria-label="t('story.helper.hideAnswer')"
        @click="holoOpen = false"
      >
        ×
      </button>
      <span class="holo-q">{{ shown.quote ? `「${shown.quote}」 ` : '' }}{{ shown.question }}</span>
      <span v-if="asking" class="holo-a wait" role="status">{{ t('story.helper.thinking') }}</span>
      <span v-else class="holo-a">{{ shown.answer }}</span>
    </div>

    <span v-if="holoOpen && shown" class="beam" aria-hidden="true" />

    <!-- 從泡泡拉出來的資訊框：只有上下兩條邊 -->
    <div v-show="open" class="hud" role="dialog" :aria-label="t('story.helper.title')">
      <span class="link" aria-hidden="true" />
      <div class="hud-head">
        <span class="led" aria-hidden="true" />
        <span aria-hidden="true">LOOKUP</span>
        <span class="hud-title">{{ t('story.helper.title') }}</span>
        <span v-if="remaining !== undefined" class="hud-left">{{
          t('story.helper.remaining', { n: remaining })
        }}</span>
        <button
          type="button"
          class="hud-x"
          :aria-label="t('story.helper.close')"
          @click="setOpen(false)"
        >
          ×
        </button>
      </div>
      <form class="hud-term" @submit.prevent="ask">
        <span v-if="quote" class="hud-q">{{ t('story.helper.quote', { text: quote }) }}</span>
        <span class="prompt" aria-hidden="true">&gt;</span>
        <input
          ref="field"
          v-model="input"
          :maxlength="LOOKUP_QUESTION_MAX"
          :placeholder="closedText || t('story.helper.placeholder')"
          :aria-label="t('story.helper.inputLabel')"
          :disabled="!canAsk"
          @keydown="onKeydown"
        />
        <button type="submit" :disabled="!canAsk || asking || !input.trim()">
          {{ t('story.helper.send') }}
        </button>
      </form>
    </div>

    <span class="nudge" :class="{ on: awake }" aria-hidden="true">{{
      t('story.helper.nudge')
    }}</span>

    <button
      type="button"
      class="orb"
      :aria-label="t('story.helper.orbLabel')"
      :aria-expanded="open"
      @click="open ? setOpen(false) : openWith()"
    >
      <span class="fizz" aria-hidden="true"><i /><i /><i /></span>
      <SquidMascot :size="44" color="#ffffff" class="critter" />
    </button>
    <span class="orb-label" aria-hidden="true">{{ t('story.helper.name') }}</span>
  </div>
</template>

<style scoped>
.squid-helper {
  --cyan: #59d8ee;
  --orb: max(56px, 7.5cqw);
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 8;
}
.squid-helper > * {
  pointer-events: auto;
}
.squid-helper > .nudge,
.squid-helper > .orb-label {
  pointer-events: none;
}

/* ---------- 泡泡 ---------- */
.orb {
  position: absolute;
  right: 2.5%;
  bottom: 7%;
  width: var(--orb);
  height: var(--orb);
  padding: 0;
  border: 0;
  border-radius: 50%;
  cursor: pointer;
  background:
    radial-gradient(circle at 32% 26%, rgb(255 255 255 / 0.9), transparent 16%),
    radial-gradient(circle at 70% 75%, rgb(255 255 255 / 0.25), transparent 22%),
    radial-gradient(circle at 50% 60%, rgb(185 241 230 / 0.32), rgb(142 184 177 / 0.12) 70%);
  box-shadow:
    inset 0 0 0 1.5px rgb(255 255 255 / 0.75),
    inset -0.8cqw -1cqw 1.6cqw rgb(210 158 151 / 0.35),
    0 0 2cqw rgb(200 240 255 / 0.25);
  /* 平常暗一點、小一點；不是真的變黑，免得像壞掉 */
  opacity: 0.55;
  filter: saturate(0.5) brightness(0.85);
  scale: 0.85;
  animation: orb-float 5s ease-in-out infinite;
  transition:
    opacity 0.35s,
    filter 0.35s,
    scale 0.4s cubic-bezier(0.34, 1.56, 0.64, 1),
    box-shadow 0.35s;
}
.orb:hover,
.orb:focus-visible,
.awake .orb,
.open .orb {
  opacity: 1;
  filter: none;
  scale: 1.08;
}
.open .orb {
  box-shadow:
    inset 0 0 0 1.5px rgb(255 255 255 / 0.75),
    inset 0 0 1.2cqw rgb(89 216 238 / 0.45),
    0 0 2cqw rgb(89 216 238 / 0.55);
}
.orb:focus-visible {
  outline: 2px solid #f3efe6;
  outline-offset: 3px;
}
.awake .orb {
  animation:
    orb-float 5s ease-in-out infinite,
    orb-nudge 0.9s cubic-bezier(0.34, 1.56, 0.64, 1) 2;
}
@keyframes orb-float {
  50% {
    transform: translateY(-0.6cqw);
  }
}
@keyframes orb-nudge {
  40% {
    scale: 1.2;
  }
}
/* 小魷跟著泡泡一起縮放：高度是泡泡的 72%（圖的寬高比是 126:191） */
.critter {
  position: absolute;
  left: 50%;
  top: 52%;
  width: 47.5%;
  height: 72%;
  transform: translate(-50%, -50%);
  filter: drop-shadow(0 0 1px #fff);
}
.fizz i {
  position: absolute;
  bottom: 12%;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  border: 1px solid rgb(255 255 255 / 0.85);
  animation: fizz 3s linear infinite;
}
.fizz i:nth-child(1) {
  left: 30%;
}
.fizz i:nth-child(2) {
  left: 58%;
  animation-delay: -1.2s;
}
.fizz i:nth-child(3) {
  left: 44%;
  animation-delay: -2.1s;
}
@keyframes fizz {
  from {
    transform: translateY(0);
    opacity: 0;
  }
  20% {
    opacity: 1;
  }
  to {
    transform: translateY(calc(var(--orb) * -0.6));
    opacity: 0;
  }
}
.orb-label {
  position: absolute;
  right: 2.5%;
  bottom: calc(7% - 1.6em);
  width: var(--orb);
  text-align: center;
  font-size: max(11px, 0.9cqw);
  color: rgb(230 245 245 / 0.8);
  text-shadow: 0 1px 3px #000;
  opacity: 0.4;
  transition: opacity 0.35s;
}
.orb:hover + .orb-label,
.awake .orb-label,
.open .orb-label {
  opacity: 1;
}
.nudge {
  position: absolute;
  right: calc(2.5% + var(--orb) + 8px);
  bottom: calc(7% + var(--orb) * 0.25);
  padding: 0.4em 0.9em;
  border-radius: 1em 1em 0.3em 1em;
  background: rgb(255 255 255 / 0.88);
  color: #33403f;
  font-size: max(13px, 1cqw);
  white-space: nowrap;
  opacity: 0;
  transform: translateX(0.5cqw);
  transition:
    opacity 0.3s,
    transform 0.3s;
}
.nudge.on {
  opacity: 1;
  transform: none;
}

/* ---------- 資訊框：只有上下兩條邊，像任務列；左邊淡出，右邊接到泡泡 ---------- */
.hud {
  position: absolute;
  right: calc(2.5% + var(--orb) + 3cqw);
  bottom: calc(7% + var(--orb) * 0.15);
  width: min(34cqw, 60%);
  min-width: 260px;
  padding: 0.6em 1em 0.7em 2em;
  background:
    repeating-linear-gradient(180deg, rgb(89 216 238 / 0.05) 0 1px, transparent 1px 3px),
    linear-gradient(90deg, rgb(4 16 24 / 0), rgb(6 24 32 / 0.9) 14%, rgb(6 24 32 / 0.92));
  color: #c9f6ff;
  font-size: max(13px, 1.05cqw);
  line-height: 1.6;
  text-shadow: 0 0 0.4cqw rgb(89 216 238 / 0.4);
  transform-origin: 100% 50%;
  animation: hud-open 0.4s cubic-bezier(0.22, 1, 0.36, 1);
}
@keyframes hud-open {
  from {
    opacity: 0;
    transform: scaleX(0.02);
  }
}
.hud::before,
.hud::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--cyan) 18%, var(--cyan));
  box-shadow: 0 0 0.6cqw rgb(89 216 238 / 0.8);
}
.hud::before {
  top: 0;
}
.hud::after {
  bottom: 0;
}
.link {
  position: absolute;
  left: 100%;
  top: 50%;
  width: 3cqw;
  height: 1.5px;
  background: var(--cyan);
  box-shadow: 0 0 0.5cqw var(--cyan);
}
.link::after {
  content: '';
  position: absolute;
  right: -3px;
  top: -2.5px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--cyan);
}
.hud-head {
  display: flex;
  align-items: center;
  gap: 0.6em;
  margin-bottom: 0.4em;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 0.85em;
  letter-spacing: 0.15em;
  color: var(--cyan);
}
.led {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--cyan);
  box-shadow: 0 0 6px var(--cyan);
  animation: led 1.6s steps(2) infinite;
}
@keyframes led {
  50% {
    opacity: 0.3;
  }
}
.hud-title {
  font-family: inherit;
  letter-spacing: 0.05em;
  color: #eafdff;
}
.hud-left {
  margin-left: auto;
  opacity: 0.8;
}
.hud-x,
.holo-x {
  border: 0;
  background: none;
  color: var(--cyan);
  font-size: 1.3em;
  line-height: 1;
  cursor: pointer;
}
.hud-term {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5em;
}
.prompt {
  color: var(--cyan);
  font-family: ui-monospace, Consolas, monospace;
}
.hud-q {
  flex-basis: 100%;
  font-size: 0.85em;
  color: rgb(201 246 255 / 0.75);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hud-term input {
  flex: 1;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: #eafdff;
  font: inherit;
  caret-color: var(--cyan);
}
.hud-term input::placeholder {
  color: rgb(168 243 255 / 0.5);
}
.hud-term input:focus-visible {
  box-shadow: 0 1px 0 var(--cyan);
}
.hud-term button {
  border: 1px solid rgb(89 216 238 / 0.6);
  background: none;
  color: var(--cyan);
  font: inherit;
  font-size: 0.9em;
  padding: 0.05em 0.7em;
  cursor: pointer;
}
.hud-term button:disabled {
  opacity: 0.4;
  cursor: default;
}

/* ---------- 回答：小魷頭上的全息投影 ---------- */
.holo {
  position: absolute;
  right: 0.5%;
  bottom: calc(7% + var(--orb) * 1.4);
  width: min(30cqw, 50%);
  min-width: 240px;
  max-height: 45%;
  overflow-y: auto;
  padding: 0.6em 1em;
  color: #eafdff;
  font-size: max(14px, 1.2cqw);
  line-height: 1.7;
  white-space: pre-line;
  text-shadow:
    0 0 0.6cqw rgb(89 216 238 / 0.9),
    0 0 0.15cqw rgb(168 243 255 / 0.9);
  background:
    repeating-linear-gradient(180deg, rgb(168 243 255 / 0.09) 0 2px, transparent 2px 4px),
    rgb(4 18 26 / 0.6);
  animation: holo-open 0.52s ease-out;
}
@keyframes holo-open {
  0% {
    opacity: 0;
    transform: scaleY(0.05);
    filter: brightness(3);
  }
  60% {
    opacity: 1;
    transform: scaleY(1.02);
  }
  80% {
    opacity: 0.6;
  }
  100% {
    opacity: 1;
    transform: none;
    filter: none;
  }
}
.holo.error .holo-a {
  color: #ffd2cc;
}
.holo-x {
  position: absolute;
  top: 0.2em;
  right: 0.4em;
}
.holo-q {
  display: block;
  margin: 0 1.6em 0.2em 0;
  font-size: 0.75em;
  opacity: 0.75;
  white-space: normal;
}
.holo-a.wait::after {
  content: '▍';
  animation: led 0.8s steps(2) infinite;
}
/* 投影往下照到泡泡的光束 */
.beam {
  position: absolute;
  right: calc(2.5% - var(--orb) * 0.1);
  bottom: calc(7% + var(--orb) * 0.95);
  width: calc(var(--orb) * 1.2);
  height: calc(var(--orb) * 0.45);
  background: linear-gradient(0deg, rgb(168 243 255 / 0.5), transparent);
  clip-path: polygon(40% 100%, 60% 100%, 100% 0, 0 0);
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .orb,
  .awake .orb,
  .fizz i,
  .led,
  .hud,
  .holo,
  .holo-a.wait::after {
    animation: none;
  }
}
</style>
