<script setup lang="ts">
/**
 * 沉浸模式的導魷立繪（會動的 Live2D 風格模型）。
 * 模型用 PSD2Live 做，匯出成 web 格式：public/live2d/daoyu/ 的 daoyu.p2lrt（模型）＋ p2l_runtime.wasm（runtime），
 * 由 src/lib/p2l/p2l.js（PSD2Live 網頁播放器，MIT）用 WebGL 畫出來。
 *
 * - 表情：expression 對應到模型裡的表情（sq_normal、sq_thinking…），換表情時模型自己淡入淡出
 * - 會自己眨眼、呼吸，眼睛跟著滑鼠看；使用者設定「減少動態效果」時只眨眼，不呼吸、不跟著看
 * - 分頁切到背景時停止繪圖，省電
 * - 載入失敗（瀏覽器不支援 WebGL／WebAssembly、下載失敗）時發出 error，由外層換成 SVG 魷魚
 * - 裝飾用（外層 aria-hidden），表情的意思由對話框的文字說明
 *
 * 用法：<DaoyuLive2D expression="thinking" @error="failed = true" />
 */
import { onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue'
import { useEventListener, useMediaQuery } from '@vueuse/core'
import type { P2LPlayer } from '@/lib/p2l/p2l'
import { LIVE2D_EXPRESSIONS, type StoryExpression } from './storyExpression'

const props = defineProps<{ expression: StoryExpression }>()
const emit = defineEmits<{ error: [] }>()

const BLINK = 1
const BREATH = 2
const LOOK = 4

const base = import.meta.env.BASE_URL
const canvas = useTemplateRef<HTMLCanvasElement>('canvas')
const ready = ref(false)
const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
let player: P2LPlayer | null = null
let disposed = false

function applyExpression() {
  player?.expression(LIVE2D_EXPRESSIONS[props.expression])
}
function applyMotion() {
  if (!player) return
  player.behaviors(reducedMotion.value ? BLINK : BLINK | BREATH | LOOK)
  if (reducedMotion.value) player.lookAt(0, 0)
}

onMounted(async () => {
  try {
    // 播放器另外打包，打開沉浸模式才下載
    const { P2LPlayer } = await import('@/lib/p2l/p2l.js')
    if (disposed || !canvas.value) return
    const created = await P2LPlayer.create(
      canvas.value,
      `${base}live2d/daoyu/p2l_runtime.wasm`,
      `${base}live2d/daoyu/daoyu.p2lrt`,
    )
    if (disposed) {
      created.dispose()
      return
    }
    player = created
    applyMotion()
    applyExpression()
    ready.value = true
  } catch {
    emit('error')
  }
})

onBeforeUnmount(() => {
  disposed = true
  player?.dispose()
  player = null
})

watch(() => props.expression, applyExpression)
watch(reducedMotion, applyMotion)

/**
 * 跟著滑鼠轉頭的幅度上限（模型的 -1～1 只用中間這段）：模型轉到 ±1 時臉會滑出頭髮外面、
 * 耳朵和鼻子跑掉（游標在右下角的輸入框時很明顯），±0.35 看起來還自然
 */
const LOOK_RANGE = 0.35

// 眼睛跟著滑鼠：以立繪中心為原點，換算成 -LOOK_RANGE～LOOK_RANGE
useEventListener(window, 'pointermove', (event: PointerEvent) => {
  if (!player || reducedMotion.value || !canvas.value) return
  const r = canvas.value.getBoundingClientRect()
  const x = ((event.clientX - r.left) / r.width) * 2 - 1
  const y = 1 - ((event.clientY - (r.top + r.height * 0.3)) / r.height) * 2
  const clamp = (v: number) => Math.max(-1, Math.min(1, v)) * LOOK_RANGE
  player.lookAt(clamp(x), clamp(y))
})
useEventListener(document, 'visibilitychange', () => {
  if (!player) return
  if (document.hidden) player.stop()
  else player.start()
})
</script>

<template>
  <div class="daoyu-live2d-frame" aria-hidden="true">
    <canvas ref="canvas" class="daoyu-live2d" :class="{ ready }" :data-expression="expression" />
  </div>
</template>

<style scoped>
.daoyu-live2d-frame {
  width: 100%;
  height: 100%;
}
.daoyu-live2d {
  display: block;
  width: 100%;
  height: 100%;
  opacity: 0;
  transition: opacity 0.4s ease;
}
.daoyu-live2d.ready {
  opacity: 1;
}
@media (prefers-reduced-motion: reduce) {
  .daoyu-live2d {
    transition: none;
  }
}
</style>
