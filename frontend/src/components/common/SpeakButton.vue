<script setup lang="ts">
/**
 * 朗讀按鈕（喇叭圖示）。對應 Figma 元件「sound_max」（node 788:4541）。
 * 用瀏覽器內建語音唸出 text；再按一次停止。瀏覽器不支援時不顯示。
 *
 * 朗讀中：喇叭的兩道聲波會輪流閃爍（Figma 圖示是一張圖，所以朗讀中改用同一組路徑的內嵌 SVG 才能分開動）；
 * 使用者設定減少動態效果時不閃。按下有縮放回彈手感（v-press）。
 *
 * 用法：<SpeakButton id="m1" text="你覺得正義是什麼？" />
 */
import { onBeforeUnmount } from 'vue'
import { SoundIcon } from '@/components/icons'
import { useSpeech } from '@/composables/useSpeech'
import { vPress } from '@/composables/useTactile'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{
  /** 用來分辨是哪一則在朗讀，例如 message_id */
  id: string
  text: string
}>()

const { supported, isSpeaking, toggle, stop } = useSpeech()

// 離開頁面時停止朗讀，不然換頁後還會一直唸
onBeforeUnmount(() => {
  if (isSpeaking(props.id)) stop()
})
</script>

<template>
  <button
    v-if="supported"
    v-press
    type="button"
    class="rounded text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
    :aria-label="isSpeaking(props.id) ? t('chat.stopSpeak') : t('chat.speak')"
    :aria-pressed="isSpeaking(props.id)"
    @click="toggle(props.id, props.text)"
  >
    <!-- 路徑同 src/assets/icons/sound-max.svg（顏色 #4F595D），拆成喇叭＋兩道聲波 -->
    <svg
      v-if="isSpeaking(props.id)"
      width="24"
      height="24"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="M3.15838 13.9306C2.44537 12.7423 2.44537 11.2577 3.15838 10.0694C3.37596 9.70674 3.73641 9.45272 4.1511 9.36978L5.84413 9.03117C5.94499 9.011 6.03591 8.95691 6.10176 8.87788L8.17085 6.39498C9.3534 4.97592 9.94468 4.26638 10.4723 4.45742C11 4.64846 11 5.57207 11 7.41928L11 16.5807C11 18.4279 11 19.3515 10.4723 19.5426C9.94468 19.7336 9.3534 19.0241 8.17085 17.605L6.10176 15.1221C6.03591 15.0431 5.94499 14.989 5.84413 14.9688L4.1511 14.6302C3.73641 14.5473 3.37596 14.2933 3.15838 13.9306Z"
        stroke="currentColor"
        stroke-width="2"
      />
      <path
        class="speak-wave"
        d="M15.5355 8.46447C16.4684 9.39732 16.9948 10.6611 17 11.9803C17.0052 13.2996 16.4888 14.5674 15.5633 15.5076"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
      />
      <path
        class="speak-wave speak-wave-2"
        d="M19.6569 6.34314C21.1494 7.83572 21.9916 9.85769 21.9999 11.9685C22.0083 14.0793 21.182 16.1078 19.7012 17.6121"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
      />
    </svg>
    <SoundIcon v-else />
  </button>
</template>

<style scoped>
@media (prefers-reduced-motion: no-preference) {
  .speak-wave {
    animation: speak-wave 0.9s ease-in-out infinite;
  }
  .speak-wave-2 {
    animation-delay: 0.15s;
  }
}
@keyframes speak-wave {
  50% {
    opacity: 0.2;
  }
}
</style>
