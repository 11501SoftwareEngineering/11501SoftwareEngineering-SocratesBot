<script setup lang="ts">
/**
 * 沉浸模式的字幕（現在這一句）：說話的人＋打字機文字＋分頁提示 ▾＋朗讀按鈕。
 * 同一個元件實例對應「一句話」（外層用 :key 換句子時會重新開始）；這句話的文字可以邊串流邊變長。
 *
 * - 打字機固定每秒 30 字：串流比打字快就等打字機追上去，比打字慢就等文字進來。
 *   串流中只顯示到最後一個完整句子（completedPrefix），分頁的位置才不會跳動
 * - 放不下就分頁（paginate）；點字幕、按 Enter 或空白鍵（焦點不在輸入框、按鈕時）：
 *   還在打字 → 立刻顯示完這一頁；打完了 → 下一頁。還有下一頁時句尾有 ▾
 * - 整句都顯示完（最後一頁打完、不在串流中）時發出 done，外層才把輸入框叫出來
 * - 「減少動態效果」：文字直接全部顯示
 * - 無障礙：整句話放在 sr-only 的 aria-live 區（串流結束才放，只會念一次），
 *   一個字一個字打出來的文字 aria-hidden，不會被螢幕閱讀器逐字念出來
 *
 * 用法：
 *   <StoryDialogue :key="line.key" speaker="ai" name="導魷" :text="reply" :streaming="isStreaming"
 *     speak-id="m1" speakable @done="lineDone = true" />
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useEventListener, useMediaQuery } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import SpeakButton from '@/components/common/SpeakButton.vue'
import { useTypewriter } from '@/composables/useTypewriter'
import { completedPrefix, paginate } from './storyPaging'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    speaker: 'ai' | 'student'
    name: string
    text: string
    /** 這句話還在串流中（文字還會變長） */
    streaming?: boolean
    /** 不用打字機，一次顯示（學生自己剛送出的回答） */
    instant?: boolean
    /** 放不下時分頁（學生自己的回答不分頁，太長就捲動） */
    paged?: boolean
    /** 顯示朗讀按鈕，念整句話；speakId 用來分辨是哪一則 */
    speakable?: boolean
    speakId?: string
  }>(),
  { streaming: false, instant: false, paged: true, speakable: false, speakId: '' },
)
const emit = defineEmits<{ done: [] }>()

const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')

const target = computed(() => (props.streaming ? completedPrefix(props.text) : props.text))
const pages = computed(() => (props.paged ? paginate(target.value) : [target.value]))
const pageIndex = ref(0)
const page = computed(() => pages.value[Math.min(pageIndex.value, pages.value.length - 1)] ?? '')
const chars = computed(() => Array.from(page.value))
const typewriter = useTypewriter(() => chars.value.length, {
  instant: () => props.instant || reducedMotion.value,
})
const visible = computed(() => chars.value.slice(0, typewriter.typed.value).join(''))

const pageDone = computed(() => typewriter.typed.value >= chars.value.length)
const hasNext = computed(() => pageIndex.value < pages.value.length - 1)
const showMore = computed(() => pageDone.value && hasNext.value)
const allDone = computed(
  () => !props.streaming && !!target.value && pageDone.value && !hasNext.value,
)
watch(
  allDone,
  (done) => {
    if (done) emit('done')
  },
  { immediate: true },
)

/** 螢幕閱讀器念的整句話：串流結束才有內容，整句只念一次 */
const mounted = ref(false)
// 等元件掛上去之後才放文字：新出現的 aria-live 區一開始就有內容，螢幕閱讀器常常不會念
onMounted(() => (mounted.value = true))
const announced = computed(() =>
  mounted.value && props.speaker === 'ai' && !props.streaming && props.text
    ? `${props.name}：${props.text}`
    : '',
)

/** 點一下、Enter、空白鍵：打字中先顯示完這一頁，打完了翻下一頁 */
function advance() {
  if (!pageDone.value) typewriter.finish()
  else if (hasNext.value) {
    pageIndex.value++
    typewriter.reset()
  }
}

/** 焦點在輸入框、按鈕、連結這些自己會處理 Enter／空白鍵的元素時，不要攔截 */
function ownsKey(el: EventTarget | null): boolean {
  return (
    el instanceof HTMLElement &&
    (el.isContentEditable || !!el.closest('input, textarea, select, button, a, [role="button"]'))
  )
}
useEventListener(window, 'keydown', (event: KeyboardEvent) => {
  if (event.key !== 'Enter' && event.key !== ' ') return
  if (event.defaultPrevented || event.repeat || event.isComposing) return
  if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return
  if (ownsKey(event.target) || ownsKey(document.activeElement)) return
  // 有視窗開著（達成目標、提早結束）時，按鍵是給視窗用的
  if (document.querySelector('[role="dialog"], [role="alertdialog"]')) return
  event.preventDefault()
  advance()
})

defineExpose({ advance })
</script>

<template>
  <div
    class="story-sub cursor-pointer"
    :class="speaker === 'student' ? 'me' : 'ai'"
    :aria-label="t('story.dialogueLabel')"
    role="group"
    @click="advance"
  >
    <p class="sr-only" aria-live="polite">{{ announced }}</p>
    <p class="story-text slim-scroll" aria-hidden="true">
      <span class="who">{{ name }}</span
      ><span class="say">{{ visible }}</span
      ><span v-if="showMore" class="story-more" role="img" :aria-label="t('story.nextPage')"
        >▾</span
      >
    </p>
    <span v-if="speakable && !streaming && text" class="speak" @click.stop>
      <SpeakButton :id="speakId" :text="text" />
    </span>
  </div>
</template>

<style scoped>
.story-sub {
  position: relative;
  max-width: 100%;
}
.story-text {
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
}
.who {
  margin-right: 0.8cqw;
  font-size: max(12px, 1.2cqw);
  letter-spacing: 0.3em;
  color: #d29e97;
}
.me .who {
  color: #8eb8b1;
}
.me .say {
  color: #d8ece8;
}
.story-more {
  display: inline-block;
  margin-left: 0.4em;
  opacity: 0.75;
  animation: story-more 1.1s ease-in-out infinite;
}
@keyframes story-more {
  50% {
    transform: translateY(0.2em);
  }
}
.speak {
  position: absolute;
  top: 50%;
  right: -2.6em;
  transform: translateY(-50%);
  /* 喇叭圖示是寫死的深色，在舞台上看不清楚：換成白色 */
  filter: brightness(0) invert(1);
  opacity: 0.8;
}
@media (prefers-reduced-motion: reduce) {
  .story-more {
    animation: none;
  }
}
</style>
