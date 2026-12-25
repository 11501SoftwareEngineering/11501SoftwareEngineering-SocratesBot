<script setup lang="ts">
/**
 * 沉浸模式的導魷立繪。平常用 Live2D 模型（DaoyuLive2D），模型載入失敗
 * （瀏覽器不支援 WebGL／WebAssembly、下載失敗）時換成 SVG 魷魚（SquidSprite），對話照常進行。
 * 大小由外層決定（填滿外層）。
 *
 * 用法：<StorySprite expression="thinking" />
 */
import { ref } from 'vue'
import DaoyuLive2D from './DaoyuLive2D.vue'
import SquidSprite from './SquidSprite.vue'
import type { StoryExpression } from './storyExpression'

defineProps<{ expression: StoryExpression }>()
const failed = ref(false)
</script>

<template>
  <div class="story-sprite h-full w-full" :data-expression="expression">
    <SquidSprite v-if="failed" :expression="expression" class="mx-auto h-full" />
    <DaoyuLive2D v-else :expression="expression" @error="failed = true" />
  </div>
</template>
