<script setup lang="ts">
/**
 * 沉浸模式的舞台（design-lab 12 號「5 組合版」）：海底遺跡背景（微微模糊、很慢地飄）、
 * 四周漸暗、下方加深讓字幕看得清楚，再加幾顆往上飄的氣泡。立繪、字幕、小魷放在 slot。
 *
 * - asking：輪到學生回答時四周再暗一點，把注意力集中到字幕和輸入框
 * - 舞台是 container（container-type: inline-size），裡面的字級、間距用 cqw，跟著舞台寬度縮放
 * - full：鋪滿整個視窗（沉浸模式全螢幕），沒有圓角
 * - 「減少動態效果」：背景不飄、沒有氣泡
 *
 * 用法：<StoryStage :asking="asking">…</StoryStage>
 */
import { useI18n } from 'vue-i18n'
import bgUrl from '@/assets/story/bg-library.webp'

defineProps<{ asking?: boolean; full?: boolean }>()
const { t } = useI18n()

// 氣泡：位置、大小、飄升時間、延遲都固定，不用亂數（畫面才不會每次重畫都跳）
const BUBBLES = [
  { left: '8%', size: 8, duration: 16, delay: -2 },
  { left: '27%', size: 12, duration: 21, delay: -9 },
  { left: '71%', size: 10, duration: 19, delay: -13 },
  { left: '90%', size: 14, duration: 24, delay: -6 },
]
</script>

<template>
  <section
    class="stage relative overflow-clip"
    :class="[{ asking, full }, full ? 'rounded-none' : 'rounded-2xl']"
    :aria-label="t('story.stageLabel')"
  >
    <div
      class="stage-bg absolute"
      :style="{ backgroundImage: `url(${bgUrl})` }"
      aria-hidden="true"
    />
    <div class="pointer-events-none absolute inset-0" aria-hidden="true">
      <span
        v-for="(b, i) in BUBBLES"
        :key="i"
        class="bubble"
        :style="{
          left: b.left,
          width: `${b.size}px`,
          height: `${b.size}px`,
          animationDuration: `${b.duration}s`,
          animationDelay: `${b.delay}s`,
        }"
      />
    </div>
    <slot />
    <div class="stage-vig pointer-events-none absolute inset-0" aria-hidden="true" />
    <div class="stage-shade pointer-events-none absolute inset-x-0 bottom-0" aria-hidden="true" />
    <slot name="front" />
  </section>
</template>

<style scoped>
/*
 * 縮小（放在頁面裡）：固定 16:9，跟全螢幕的構圖一樣，不同螢幕看到的畫面也一樣。
 * 寬度用滿對話欄，但高度不能超過「視窗高度扣掉上面的標題」，太矮的視窗就整個等比例縮小、置中；
 * 手機橫放時高度幾乎佔滿畫面。
 */
.stage {
  --stage-max-h: calc(100dvh - 220px);
  container-type: inline-size;
  width: min(100%, calc(var(--stage-max-h) * 16 / 9));
  aspect-ratio: 16 / 9;
  margin-inline: auto;
  background: #0b1a20;
}
@media (max-height: 560px) {
  .stage {
    --stage-max-h: calc(100dvh - 16px);
  }
}
/* 全螢幕：整個視窗都是舞台 */
.stage.full {
  width: 100%;
  height: 100dvh;
  aspect-ratio: auto;
}
.stage-bg {
  inset: -2%;
  background-size: cover;
  background-position: center;
  filter: blur(2px) saturate(0.8) contrast(0.85) brightness(0.92);
  animation: stage-drift 24s ease-in-out infinite alternate;
}
@keyframes stage-drift {
  to {
    transform: scale(1.04) translateX(-1%);
  }
}
/* 四周漸暗；輪到學生回答時再暗一點 */
.stage-vig {
  background: radial-gradient(ellipse 70% 75% at 50% 40%, transparent 50%, rgb(3 12 18 / 0.6) 100%);
  opacity: 0.85;
  transition: opacity 0.8s;
}
.stage-shade {
  height: 42%;
  background: linear-gradient(180deg, transparent, rgb(3 12 18 / 0.8));
  opacity: 0.85;
  transition: opacity 0.8s;
}
.stage.asking .stage-vig,
.stage.asking .stage-shade {
  opacity: 1;
}
.bubble {
  position: absolute;
  bottom: -30px;
  border-radius: 9999px;
  border: 1.5px solid rgb(255 255 255 / 0.45);
  background: rgb(255 255 255 / 0.08);
  animation: stage-rise linear infinite;
}
@keyframes stage-rise {
  from {
    transform: translate(0, 0);
    opacity: 0;
  }
  10% {
    opacity: 1;
  }
  50% {
    transform: translate(10px, -45dvh);
  }
  90% {
    opacity: 1;
  }
  to {
    transform: translate(-6px, -95dvh);
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  .stage-bg {
    animation: none;
  }
  .bubble {
    display: none;
  }
}
</style>
