<script setup lang="ts">
/**
 * 導魷立繪（SVG 版）。路徑和 assets/brand/logo-icon.svg 一樣，只是把觸手、鰭、眼睛、腮紅分組，才能各自做動畫。
 * 5 種表情的臉都畫在同一張 SVG 裡，換表情時只切換哪一組顯示（透明度漸變），所以是柔和的淡入淡出：
 *   normal    圓眼睛，每 5 秒左右眨一次眼，觸手輕輕擺動
 *   thinking  眼睛看向右上方、鰭快速小幅擺動、頭旁邊出現「…」想法泡泡
 *   happy     眼睛是向上的弧線（^ ^）、整隻小小彈跳
 *   pout      腮紅鼓大、嘴巴噘成小小的圈
 *   helpless  半閉的眼睛（上半被眼皮蓋住）、額角一滴汗
 * 所有動畫都是 CSS；使用者設定「減少動態效果」時全部停掉，只剩靜態表情。
 * 之後換成立繪圖片時，不用改這個檔：改 storySprites.ts 的表情對應就好。
 */
import { useId } from 'vue'
import type { StoryExpression } from './storyExpression'

defineProps<{ expression: StoryExpression }>()

const maskId = `squid-mask-${useId()}`

const LINE = '#8EB8B1'
const CHEEK = '#D29E97'
const WIDTH = 5.88235

const TENTACLES = [
  'M111.049 99.5294L120.601 124.372C120.972 125.339 120.004 126.279 119.049 125.88L95 115.83',
  'M83.4528 34.7059C93.7862 50.2353 109.569 83.4586 90.2764 99.1764C73.4529 112.882 62.8012 122.351 59.1764 132.059C54.0588 145.765 53.7058 159 53.7058 176.882C53.7058 180.652 56.647 184.647 59.8823 186.235C63.1176 187.823 69.4022 188.588 73.2352 183.235C77.0682 177.882 73.9411 168.588 67 168.588',
  'M62.7647 99.2353C63.6667 103.863 61.5038 114.175 52.2353 121.647C40.7059 130.941 42.267 139.941 40.7059 144C39.1448 148.059 34.7647 150 31.9412 150C27.3529 150 24.8824 147 24 144.647',
  'M8.11768 129.294C16.1177 131.765 24.0589 131.284 33 125.353C44.8824 117.471 48.4706 106.529 48.4706 98.9412',
  'M70.1765 157.294C70.2943 147.452 75.3062 125.391 94.4118 115.882',
  'M4.00012 102.882C3.78443 105.902 5.20481 111.4 9.94128 115.118C13.539 117.941 20.4486 117.786 25.4707 115.118C31.1177 112.118 36.1413 100.329 34.8236 96',
  'M85.7646 125.059C86.9999 135.941 87.4167 138.923 88.8823 142.235C91.8235 148.882 100.882 149.529 105 142.235',
]
const HEAD_RING =
  'M112.517 101.949C120.333 92.0129 124.979 79.9552 125.85 67.3436C126.722 54.7321 123.779 42.15 117.405 31.2331C111.03 20.3162 101.519 11.5695 90.1074 6.13012C78.6958 0.690732 65.9117 -1.18975 53.4171 0.733159C40.9226 2.65607 29.2955 8.29341 20.0475 16.9123C10.7995 25.5312 4.35829 36.733 1.56132 49.0613C-1.23564 61.3897 -0.259008 74.2744 4.36426 86.0403C8.98753 97.8062 17.0436 107.909 27.4851 115.036L30.6329 110.423C21.1169 103.929 13.7748 94.7212 9.56135 83.9981C5.34786 73.2751 4.45778 61.5324 7.00684 50.2968C9.5559 39.0611 15.4262 28.8522 23.8545 20.9972C32.2829 13.1422 42.8794 8.00456 54.2665 6.25209C65.6536 4.49962 77.3046 6.21343 87.7047 11.1707C98.1049 16.128 106.773 24.0994 112.583 34.0487C118.392 43.998 121.074 55.4649 120.279 66.9587C119.485 78.4524 115.251 89.4414 108.129 98.4969L112.517 101.949Z'
const FIN =
  'M32.4707 50.7058C26.706 50.7058 18.4217 46.5292 26.706 36.588C30.8825 31.5762 40.3531 23.3927 47.0001 19.7058C60.5295 12.2012 61.7231 10.2665 76.9413 19.7058C86.2354 25.4706 86.4119 25.4706 98.6472 36.588C106.492 43.7164 98.6472 50.7058 93.0589 50.7058'
const SIDE = 'M42.8824 34.7647C33.1177 48.7647 15.7059 83.1176 34.0588 95.4706'
</script>

<template>
  <!-- viewBox 左右、上方多留空間給想法泡泡和汗滴；水平中心仍在魷魚身體正中間（x=63） -->
  <svg
    class="squid"
    :data-expression="expression"
    viewBox="-24 -24 174 219"
    fill="none"
    aria-hidden="true"
    focusable="false"
  >
    <mask :id="maskId" fill="white"><path :d="HEAD_RING" /></mask>
    <g class="squid-float">
      <g class="squid-bounce">
        <g :stroke="LINE" :stroke-width="WIDTH" stroke-linecap="round">
          <path
            v-for="(d, i) in TENTACLES"
            :key="i"
            class="tent"
            :style="{ animationDelay: `${-i * 0.55}s` }"
            :d="d"
          />
        </g>
        <g>
          <!-- 頭部米白底：深海背景是青色，線條同色系會看不清楚，墊一層底讓臉跳出來 -->
          <circle cx="63" cy="63" r="58" fill="#F7F5F0" fill-opacity="0.92" />
          <path :d="HEAD_RING" :stroke="LINE" :stroke-width="WIDTH * 2" :mask="`url(#${maskId})`" />
          <path :d="SIDE" :stroke="LINE" :stroke-width="WIDTH" stroke-linecap="round" />
          <path class="fin" :d="FIN" :stroke="LINE" :stroke-width="WIDTH" />

          <!-- 眼睛：每組是一種表情，一次只顯示一組 -->
          <g class="part parts-round" :fill="LINE">
            <circle class="eye" cx="47.9411" cy="71.2353" r="4.41176" />
            <circle class="eye" cx="76.8822" cy="71.2353" r="4.41176" />
          </g>
          <g class="part parts-up" :fill="LINE">
            <circle class="eye" cx="52.5" cy="66" r="4.41176" />
            <circle class="eye" cx="81.5" cy="66" r="4.41176" />
          </g>
          <g
            class="part parts-happy"
            :stroke="LINE"
            stroke-width="3.8"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M43.2 74 Q47.9 65 52.7 74" />
            <path d="M72.2 74 Q76.9 65 81.6 74" />
          </g>
          <g class="part parts-half" :fill="LINE" :stroke="LINE" stroke-linecap="round">
            <path d="M43.5 71.2 A4.4 4.4 0 0 0 52.4 71.2 Z" stroke="none" />
            <path d="M42.2 71.2 H53.7" stroke-width="3" />
            <path d="M72.4 71.2 A4.4 4.4 0 0 0 81.3 71.2 Z" stroke="none" />
            <path d="M71.1 71.2 H82.6" stroke-width="3" />
          </g>

          <!-- 腮紅：嘟嘴時鼓大 -->
          <ellipse class="cheek" :fill="CHEEK" cx="40.9999" cy="82" rx="6.52941" ry="3.64706" />
          <ellipse class="cheek" :fill="CHEEK" cx="83.4703" cy="82" rx="6.52941" ry="3.64706" />

          <!-- 嘟嘴：小小的圈 -->
          <circle
            class="part parts-pout"
            cx="62.4"
            cy="85"
            r="2.7"
            :stroke="LINE"
            stroke-width="2.4"
          />

          <!-- 汗滴（無奈） -->
          <g class="part parts-sweat">
            <path
              class="drop"
              d="M104 42 C104 42 98.5 49.5 98.5 53.5 A5.5 5.5 0 0 0 109.5 53.5 C109.5 49.5 104 42 104 42 Z"
              fill="#D6E8E5"
              :stroke="LINE"
              stroke-width="2.4"
              stroke-linejoin="round"
            />
          </g>
        </g>

        <!-- 想法泡泡「…」（思考） -->
        <g class="part parts-think">
          <circle cx="112" cy="12" r="2.6" :fill="LINE" />
          <circle cx="118" cy="6" r="3.6" :fill="LINE" />
          <ellipse
            cx="133"
            cy="-5"
            rx="16"
            ry="11"
            fill="#FFFFFF"
            fill-opacity="0.85"
            :stroke="LINE"
            stroke-width="3"
          />
          <circle class="dot" cx="125" cy="-5" r="2.3" :fill="LINE" />
          <circle class="dot" cx="133" cy="-5" r="2.3" :fill="LINE" style="animation-delay: 0.2s" />
          <circle class="dot" cx="141" cy="-5" r="2.3" :fill="LINE" style="animation-delay: 0.4s" />
        </g>
      </g>
    </g>
  </svg>
</template>

<style scoped>
.squid {
  display: block;
  height: 100%;
  width: auto;
  aspect-ratio: 174 / 219;
  overflow: visible;
  /* 線條外圍一圈白色光暈，觸手在青色背景上才看得清楚 */
  filter: drop-shadow(0 0 1.5px rgb(255 255 255 / 0.95)) drop-shadow(0 0 6px rgb(255 255 255 / 0.5))
    drop-shadow(0 6px 10px rgb(20 50 50 / 0.25));
}
.tent,
.eye,
.fin,
.cheek,
.drop,
.dot {
  transform-box: fill-box;
}

/* 表情：預設全部隱藏，依 data-expression 顯示對應的那組 */
.part {
  opacity: 0;
  transition: opacity 0.25s ease;
}
[data-expression='normal'] .parts-round,
[data-expression='pout'] .parts-round,
[data-expression='thinking'] .parts-up,
[data-expression='happy'] .parts-happy,
[data-expression='helpless'] .parts-half,
[data-expression='helpless'] .parts-sweat,
[data-expression='pout'] .parts-pout,
[data-expression='thinking'] .parts-think {
  opacity: 1;
}
.cheek {
  transform-origin: center;
  transition: transform 0.25s ease;
}
[data-expression='pout'] .cheek {
  transform: scale(1.45, 1.5);
}

/* 閒置：整隻慢慢上下飄、觸手輕輕擺、偶爾眨眼 */
.squid-float {
  animation: squid-float 4.5s ease-in-out infinite;
}
.tent {
  transform-origin: 50% 0;
  animation: squid-sway 3.4s ease-in-out infinite alternate;
}
.parts-round .eye,
.parts-up .eye {
  transform-origin: center;
  animation: squid-blink 5.2s ease-in-out infinite;
}
.parts-up .eye {
  animation-delay: -1.7s;
}
/* 思考：鰭小幅快速擺動、「…」輪流變亮 */
.fin {
  transform-origin: 50% 100%;
}
[data-expression='thinking'] .fin {
  animation: squid-fin 0.34s ease-in-out infinite alternate;
}
.dot {
  transform-origin: center;
  animation: squid-dot 1.2s ease-in-out infinite;
}
/* 開心：小小彈跳 */
[data-expression='happy'] .squid-bounce {
  animation: squid-bounce 0.8s ease-in-out infinite;
}
/* 無奈：汗滴慢慢滑下來再回到原位 */
.drop {
  animation: squid-drop 2.4s ease-in-out infinite;
}

@keyframes squid-float {
  50% {
    transform: translateY(-3px);
  }
}
@keyframes squid-sway {
  from {
    transform: rotate(-2.5deg);
  }
  to {
    transform: rotate(2.5deg);
  }
}
@keyframes squid-blink {
  0%,
  93%,
  100% {
    transform: scaleY(1);
  }
  96.5% {
    transform: scaleY(0.1);
  }
}
@keyframes squid-fin {
  from {
    transform: rotate(-5deg);
  }
  to {
    transform: rotate(5deg);
  }
}
@keyframes squid-dot {
  0%,
  100% {
    opacity: 0.35;
  }
  40% {
    opacity: 1;
  }
}
@keyframes squid-bounce {
  50% {
    transform: translateY(-7px);
  }
}
@keyframes squid-drop {
  0%,
  100% {
    transform: translateY(-1px);
  }
  60% {
    transform: translateY(5px);
  }
}

/* 減少動態效果：沒有任何動畫和漸變，只剩靜態表情 */
@media (prefers-reduced-motion: reduce) {
  .squid,
  .squid * {
    animation: none !important;
    transition: none !important;
  }
}
</style>
