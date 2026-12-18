<script setup lang="ts">
/**
 * 對話輸入列（對話頁最下方）。對應 Figma 元件頁「輸入對話」（node 229:732）。
 *   白色輸入框：左邊麥克風、右邊送出；最右邊顯示剩餘回合數
 *
 * 用法：
 *   <ChatInput v-model="draft" :remaining="3" :total="5" :sending="isStreaming"
 *     :show-mic="speech.supported" :recording="speech.isListening.value"
 *     :voice-on="voice.active.value" @send="handleSend" @mic="voice.toggle" @interrupt="voice.interrupt" />
 *
 * - 像 Discord／Claude 一樣的多行輸入：Enter 送出、Shift+Enter 換行，輸入框隨內容長高（最多約 8 行，手機約 5 行，再多就捲動）
 *   - 手機上輸入框比較窄：間距、回合數徽章都縮小一點，讓輸入框寬一點
 *   - 點白色框的空白處（不是按鈕）也會把焦點移到輸入框：輸入框本身只有一行高，手機上不好點
 *   - 中文、日文輸入法選字時按的 Enter 只是確定選字，不會送出
 *   - 手機（觸控螢幕）上 Enter 是換行，用右邊的送出按鈕送出（跟 Discord、Claude 的手機版一樣）
 * - 內容是空白、送出中、或沒有剩餘回合時不能送出
 * - 最多 6000 字（後端 StreamMessageRequest 的上限）
 * - 手感動畫（使用者設定減少動態效果時全部略過）：
 *   - 按鈕按下會縮小、放開彈回（v-press）
 *   - 輸入框取得焦點時往上浮 2px 並出現柔和陰影
 *   - 真的送出時（Enter 或按送出鈕，且 canSend）送出鈕出現白色漣漪、紙飛機圖示飛出再彈回
 *   - 剩餘回合數減少時，舊數字往上滑出、新數字從下面滑上來（像里程表）；第一次顯示不動
 *   - 回合數徽章的 aria-live 只會唸新的數字，滑動中的舊數字複本是 aria-hidden
 */
import { computed, ref, watch } from 'vue'
import { MicIcon, SendIcon } from '@/components/icons'
import { useAutoGrow } from '@/composables/useAutoGrow'
import { playSendEffect, rollNumber, vPress } from '@/composables/useTactile'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    remaining?: number
    total?: number
    sending?: boolean
    disabled?: boolean
    placeholder?: string
    /** 正在聽（語音輸入中）：麥克風按鈕變色，輸入框暫時不能打字，文字由語音辨識填入 */
    recording?: boolean
    /** 顯示麥克風按鈕（瀏覽器不支援語音辨識時關掉） */
    showMic?: boolean
    /** 連續對話中（按了麥克風、還沒再按一次）：麥克風按鈕亮著；導魷在回答或在唸時也算 */
    voiceOn?: boolean
    /** 連續對話的自動送出倒數：0 表示沒有倒數；換數字就重新開始 */
    countdown?: number
    /** 倒數條跑多久（毫秒） */
    countdownMs?: number
  }>(),
  {
    countdown: 0,
    countdownMs: 1200,
    sending: false,
    disabled: false,
    recording: false,
    voiceOn: false,
    showMic: true,
  },
)

const emit = defineEmits<{ send: [text: string]; mic: []; interrupt: [] }>()
const draft = defineModel<string>({ default: '' })

/** 麥克風按鈕亮著 */
const micOn = computed(() => props.recording || props.voiceOn)
const outOfRounds = computed(() => props.remaining !== undefined && props.remaining <= 0)
const canSend = computed(
  () => !!draft.value.trim() && !props.sending && !props.disabled && !outOfRounds.value,
)

/** 後端一則回答最多 6000 字 */
const MAX_LENGTH = 6000

function handleSend() {
  if (!canSend.value) return
  emit('send', draft.value.trim())
  playSendEffect(sendButton.value)
}

const sendButton = ref<HTMLButtonElement>()

// 剩餘回合數減少：數字像里程表一樣往上翻（第一次顯示、增加時不動）
const turnsWrap = ref<HTMLElement>()
const turnsNum = ref<HTMLElement>()
watch(
  () => props.remaining,
  (now, old) => {
    if (now === undefined || old === undefined || now >= old) return
    rollNumber(turnsWrap.value, turnsNum.value, String(old))
  },
  { flush: 'post' },
)

const textarea = ref<HTMLTextAreaElement>()
const isTouch = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches

function onKeydown(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.shiftKey || isTouch) return
  // 輸入法選字中（keyCode 229 是 Safari 的情況）
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  handleSend()
}

// 依內容調整高度，最高由 CSS 的 max-h 限制，超過才捲動
useAutoGrow(textarea, draft, () => props.recording)
</script>

<template>
  <div class="flex w-full justify-center border-t border-secondary bg-background px-4 py-3">
    <div class="flex w-full max-w-[870px] items-end gap-2 sm:gap-4">
      <form
        class="relative flex min-w-0 flex-1 items-end gap-2 rounded-2xl border border-secondary bg-card px-3 py-2 transition-[transform,box-shadow] duration-200 focus-within:-translate-y-0.5 focus-within:shadow-lift focus-within:ring-[3px] focus-within:ring-ring/50 motion-reduce:transition-none"
        @submit.prevent="handleSend"
        @click.self="textarea?.focus()"
      >
        <!-- 一行字的文字框高 36px、按鈕 32px：按鈕貼底再往上 2px（mb-0.5），一行時剛好置中，多行時對齊最後一行 -->
        <button
          v-if="showMic"
          v-press
          type="button"
          :title="micOn ? t('chat.stopVoice') : t('chat.voiceHint')"
          :aria-label="micOn ? t('chat.stopVoice') : t('chat.voice')"
          :aria-pressed="micOn"
          :disabled="disabled || outOfRounds"
          class="mb-0.5 flex size-8 shrink-0 items-center justify-center rounded-full outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"
          :class="[micOn && 'bg-destructive hover:bg-destructive', recording && 'animate-pulse']"
          @click="emit('mic')"
        >
          <MicIcon class="size-4" />
        </button>
        <textarea
          ref="textarea"
          v-model="draft"
          rows="1"
          :maxlength="MAX_LENGTH"
          :aria-label="t('chat.inputLabel')"
          :placeholder="
            outOfRounds
              ? t('chat.outOfTurns')
              : recording
                ? t('chat.listening')
                : (placeholder ?? t('chat.placeholder'))
          "
          :disabled="disabled || outOfRounds"
          :readonly="recording"
          enterkeyhint="send"
          class="slim-scroll max-h-32 min-w-0 flex-1 resize-none self-center bg-transparent py-1 text-body-lg text-foreground outline-none placeholder:text-foreground/50 disabled:cursor-not-allowed sm:max-h-52"
          @keydown="onKeydown"
          @pointerdown="(recording || countdown) && emit('interrupt')"
        />
        <button
          ref="sendButton"
          v-press
          type="submit"
          :aria-label="t('chat.send')"
          :disabled="!canSend"
          class="relative mb-0.5 flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-secondary outline-none hover:brightness-[0.8] focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"
        >
          <SendIcon class="size-3.5" />
        </button>
        <span
          v-if="countdown"
          :key="countdown"
          data-auto-send
          class="auto-send-bar pointer-events-none absolute inset-x-3.5 -bottom-px h-[3px] origin-left rounded-full bg-primary"
          :style="{ animationDuration: `${countdownMs}ms` }"
          aria-hidden="true"
        />
        <span v-if="countdown" class="sr-only" role="status">{{ t('chat.autoSending') }}</span>
      </form>

      <div
        v-if="remaining !== undefined && total !== undefined"
        class="mb-2 shrink-0 rounded-2xl border border-secondary bg-secondary px-2.5 py-2 text-header text-foreground sm:px-3 sm:text-h2-title"
        aria-live="polite"
      >
        <span class="sr-only sm:not-sr-only">{{ t('chat.remaining') }}</span
        ><span ref="turnsWrap" class="relative inline-block overflow-hidden align-bottom"
          ><span ref="turnsNum" class="inline-block">{{ remaining }}</span></span
        >/{{ total }}
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 連續對話的自動送出倒數：從滿縮到沒有（減少動態效果時維持滿的，一樣會送出） */
@media (prefers-reduced-motion: no-preference) {
  .auto-send-bar {
    animation: auto-send-shrink linear forwards;
  }
}
@keyframes auto-send-shrink {
  from {
    transform: scaleX(1);
  }
  to {
    transform: scaleX(0);
  }
}
</style>
