<script setup lang="ts">
/**
 * 沉浸模式右邊的對話紀錄：沒有外框，底色從透明慢慢變深；放不下就捲動（細捲軸 .slim-scroll）。
 * 正在下面字幕顯示的那一句不放進來，同一句話不會出現兩次。
 * 打開時、有新的一句時捲到最下面；學生往回捲在看舊的內容時不會被拉走。
 *
 * 寬度由外層的 --story-log 決定（字幕、導魷、小魷也用它讓出位置）。
 *
 * 用法：<StoryLog :entries="logEntries" />
 */
import { nextTick, onMounted, useTemplateRef, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import SpeakButton from '@/components/common/SpeakButton.vue'

const { t } = useI18n()
const props = defineProps<{
  entries: { key: string; speaker: 'ai' | 'student'; name: string; text: string; speakId: string }[]
}>()

const list = useTemplateRef<HTMLElement>('list')
/** 離最下面多近算「在看最新的」 */
const NEAR_END_PX = 40
function toEnd() {
  if (list.value) list.value.scrollTop = list.value.scrollHeight
}
onMounted(toEnd)
// 舞台在全螢幕和頁面內之間搬動時，瀏覽器會把捲動位置歸零，外層要再叫一次
defineExpose({ toEnd })
watch(
  () => props.entries.length,
  () => {
    const el = list.value
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_END_PX) void nextTick(toEnd)
  },
  { flush: 'pre' },
)
</script>

<template>
  <aside class="story-log" :aria-label="t('story.backlogDescription')">
    <!-- tabindex：鍵盤使用者停在清單上，用方向鍵捲動 -->
    <ol ref="list" class="slim-scroll" tabindex="0" :aria-label="t('chat.log')">
      <li v-for="entry in entries" :key="entry.key" :class="entry.speaker">
        <span class="who">{{ entry.name }}</span
        >{{ entry.text }}
        <SpeakButton
          v-if="entry.speaker === 'ai'"
          :id="`log-${entry.speakId}`"
          :text="entry.text"
          class="log-speak"
        />
      </li>
    </ol>
  </aside>
</template>

<style scoped>
.story-log {
  position: absolute;
  top: 0;
  right: 0;
  bottom: 0;
  z-index: 4;
  width: var(--story-log);
  /* 上面留給選單 */
  padding: 48px 12px 20px 3.5cqw;
  background: linear-gradient(90deg, transparent, rgb(8 18 24 / 0.72) 18%, rgb(8 18 24 / 0.84));
  animation: story-log-in 0.35s ease-out;
}
@keyframes story-log-in {
  from {
    opacity: 0;
    transform: translateX(2cqw);
  }
}
ol {
  display: flex;
  flex-direction: column;
  gap: 1em;
  height: 100%;
  overflow-y: auto;
  padding: 24px 12px 0 0;
  /* 捲到上面的字淡出，不會在選單下面被切一半 */
  mask-image: linear-gradient(180deg, transparent, #000 24px);
  color: rgb(243 239 230 / 0.82);
  font-size: max(14px, 1.15cqw);
  line-height: 1.65;
  outline: none;
}
ol:focus-visible {
  outline: 2px solid rgb(255 255 255 / 0.6);
  outline-offset: 4px;
}
/* 內容少的時候靠下，跟字幕接在一起 */
li:first-child {
  margin-top: auto;
}
li {
  white-space: pre-line;
  overflow-wrap: anywhere;
}
li.student {
  color: rgb(216 236 232 / 0.82);
}
.who {
  display: block;
  font-size: 0.8em;
  letter-spacing: 0.2em;
  color: #d29e97;
}
.student .who {
  color: #8eb8b1;
}
.log-speak {
  display: block;
  margin-top: 0.2em;
  scale: 0.8;
  transform-origin: left;
  filter: brightness(0) invert(1);
  opacity: 0.6;
}
.log-speak:hover,
.log-speak:focus-visible {
  opacity: 1;
}
@media (prefers-reduced-motion: reduce) {
  .story-log {
    animation: none;
  }
}
</style>
