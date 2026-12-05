<script setup lang="ts">
/**
 * 會動的導魷（Figma Logo_icon node 152:84，跟 logo-icon.svg 同樣的路徑）。
 * 從 design-lab 的 shared/mascot.js 移植：觸手、頭分開成群組，才能做擺動。
 *
 * 用法：
 *   <SquidMascot :size="110" celebrate />   心滿意足：彈進來點頭，觸手擺動約 3 秒後停下
 *   <SquidMascot :size="64" swim />          結束轉場：游泳時觸手一直划（轉場本身 3 秒內結束）
 *
 * - 裝飾用（aria-hidden），旁邊的文字要自己說明。
 * - 使用者設定減少動態效果時不動。
 */
import { computed, useId } from 'vue'

const props = withDefaults(
  defineProps<{
    /** 高度（px），寬度照比例 */
    size?: number
    /** 慶祝：彈進來、點頭，觸手擺動幾下後停下（5 秒內停，不用停止按鈕） */
    celebrate?: boolean
    /** 游泳：觸手持續划動（只給短轉場用） */
    swim?: boolean
    /** 線條顏色，預設主色；放在淺色背景上要更明顯時用深一點的主色 */
    color?: string
  }>(),
  { size: 120, celebrate: false, swim: false, color: '#8EB8B1' },
)

const maskId = `squid-${useId()}`
const width = computed(() => Math.round((props.size * 126) / 191))

const COLOR = computed(() => props.color)
const PINK = '#D29E97'
const W = 5.88235

const tentacles = [
  'M111.049 99.5294L120.601 124.372C120.972 125.339 120.004 126.279 119.049 125.88L95 115.83',
  'M83.4528 34.7059C93.7862 50.2353 109.569 83.4586 90.2764 99.1764C73.4529 112.882 62.8012 122.351 59.1764 132.059C54.0588 145.765 53.7058 159 53.7058 176.882C53.7058 180.652 56.647 184.647 59.8823 186.235C63.1176 187.823 69.4022 188.588 73.2352 183.235C77.0682 177.882 73.9411 168.588 67 168.588',
  'M62.7647 99.2353C63.6667 103.863 61.5038 114.175 52.2353 121.647C40.7059 130.941 42.267 139.941 40.7059 144C39.1448 148.059 34.7647 150 31.9412 150C27.3529 150 24.8824 147 24 144.647',
  'M8.11768 129.294C16.1177 131.765 24.0589 131.284 33 125.353C44.8824 117.471 48.4706 106.529 48.4706 98.9412',
  'M70.1765 157.294C70.2943 147.452 75.3062 125.391 94.4118 115.882',
  'M4.00012 102.882C3.78443 105.902 5.20481 111.4 9.94128 115.118C13.539 117.941 20.4486 117.786 25.4707 115.118C31.1177 112.118 36.1413 100.329 34.8236 96',
  'M85.7646 125.059C86.9999 135.941 87.4167 138.923 88.8823 142.235C91.8235 148.882 100.882 149.529 105 142.235',
]
const headRing =
  'M112.517 101.949C120.333 92.0129 124.979 79.9552 125.85 67.3436C126.722 54.7321 123.779 42.15 117.405 31.2331C111.03 20.3162 101.519 11.5695 90.1074 6.13012C78.6958 0.690732 65.9117 -1.18975 53.4171 0.733159C40.9226 2.65607 29.2955 8.29341 20.0475 16.9123C10.7995 25.5312 4.35829 36.733 1.56132 49.0613C-1.23564 61.3897 -0.259008 74.2744 4.36426 86.0403C8.98753 97.8062 17.0436 107.909 27.4851 115.036L30.6329 110.423C21.1169 103.929 13.7748 94.7212 9.56135 83.9981C5.34786 73.2751 4.45778 61.5324 7.00684 50.2968C9.5559 39.0611 15.4262 28.8522 23.8545 20.9972C32.2829 13.1422 42.8794 8.00456 54.2665 6.25209C65.6536 4.49962 77.3046 6.21343 87.7047 11.1707C98.1049 16.128 106.773 24.0994 112.583 34.0487C118.392 43.998 121.074 55.4649 120.279 66.9587C119.485 78.4524 115.251 89.4414 108.129 98.4969L112.517 101.949Z'
const fin =
  'M32.4707 50.7058C26.706 50.7058 18.4217 46.5292 26.706 36.588C30.8825 31.5762 40.3531 23.3927 47.0001 19.7058C60.5295 12.2012 61.7231 10.2665 76.9413 19.7058C86.2354 25.4706 86.4119 25.4706 98.6472 36.588C106.492 43.7164 98.6472 50.7058 93.0589 50.7058'
const side = 'M42.8824 34.7647C33.1177 48.7647 15.7059 83.1176 34.0588 95.4706'
</script>

<template>
  <svg
    class="squid"
    :class="{ 'squid-celebrate': celebrate, 'squid-swim': swim }"
    :width="width"
    :height="size"
    viewBox="-4 -4 134 199"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
  >
    <mask :id="maskId" fill="white"><path :d="headRing" /></mask>
    <g class="squid-body">
      <g :stroke="COLOR" :stroke-width="W" stroke-linecap="round">
        <path
          v-for="(d, i) in tentacles"
          :key="i"
          class="squid-tent"
          :style="{ animationDelay: `${i * 70}ms` }"
          :d="d"
        />
      </g>
      <g class="squid-head">
        <path :d="headRing" :stroke="COLOR" :stroke-width="W * 2" :mask="`url(#${maskId})`" />
        <path :d="side" :stroke="COLOR" :stroke-width="W" stroke-linecap="round" />
        <path :d="fin" :stroke="COLOR" :stroke-width="W" />
        <g :fill="COLOR">
          <ellipse cx="47.9411" cy="71.2353" rx="4.41176" ry="4.41176" />
          <ellipse cx="76.8822" cy="71.2353" rx="4.41176" ry="4.41176" />
        </g>
        <g class="squid-cheeks" :fill="PINK">
          <ellipse cx="40.9999" cy="82" rx="6.52941" ry="3.64706" />
          <ellipse cx="83.4703" cy="82" rx="6.52941" ry="3.64706" />
        </g>
      </g>
    </g>
  </svg>
</template>

<style scoped>
.squid :is(.squid-body, .squid-head, .squid-tent, .squid-cheeks) {
  transform-box: fill-box;
}
.squid .squid-body {
  transform-origin: 50% 100%;
}
.squid .squid-head {
  transform-origin: 50% 60%;
}
.squid .squid-tent {
  transform-origin: 50% 0%;
}
.squid .squid-cheeks {
  transform-origin: 50% 50%;
}

/* 慶祝：彈進來＋點頭一次，觸手擺動 3 個來回（約 3 秒）後回到原位停下 */
.squid-celebrate .squid-body {
  animation: squid-pop 900ms cubic-bezier(0.2, 0.8, 0.3, 1) both;
}
.squid-celebrate .squid-tent {
  animation: squid-sway 1000ms ease-in-out 3 both;
}
.squid-celebrate .squid-cheeks {
  animation: squid-blush 700ms ease-in-out 4 alternate both;
}

/* 游泳：觸手一起往後划 */
.squid-swim .squid-tent {
  animation: squid-sway 700ms ease-in-out infinite both;
}

@keyframes squid-pop {
  0% {
    transform: translateY(16px) scale(0.6);
    opacity: 0;
  }
  45% {
    transform: translateY(-8px) scale(1.04);
    opacity: 1;
  }
  65% {
    transform: translateY(0) rotate(-6deg);
  }
  82% {
    transform: rotate(5deg);
  }
  100% {
    transform: rotate(0);
  }
}
@keyframes squid-sway {
  0%,
  100% {
    transform: rotate(0);
  }
  25% {
    transform: rotate(-7deg);
  }
  75% {
    transform: rotate(7deg);
  }
}
@keyframes squid-blush {
  from {
    transform: scale(1);
  }
  to {
    transform: scale(1.3);
  }
}

@media (prefers-reduced-motion: reduce) {
  .squid :is(.squid-body, .squid-tent, .squid-cheeks) {
    animation: none !important;
  }
}
</style>
