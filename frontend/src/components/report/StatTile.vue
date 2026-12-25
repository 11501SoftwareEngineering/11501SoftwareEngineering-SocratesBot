<script setup lang="ts">
/**
 * 統計小卡。對應 Figma P13-1 上方的「完成人數 XX/XX」「可用報告」「觀點群組」：
 * 淺灰底、陰影，左上標題、右上圖示、下面數字（顯示時從 0 數上去，v-count-up）。
 * 手機上三張排一排：標題字小一級、可以折行，圖示藏起來（只是裝飾）。
 */
import type { Component } from 'vue'
import { vCountUp } from '@/composables/useTactile'

defineProps<{ label: string; value: string; icon: Component }>()
</script>

<template>
  <div
    class="flex min-w-0 flex-col justify-between gap-2 rounded-lg bg-border px-2.5 py-3 shadow-elevated sm:px-3"
  >
    <div class="flex items-start justify-between gap-2">
      <dt class="min-w-0 text-body leading-snug text-foreground sm:text-body-lg">{{ label }}</dt>
      <component :is="icon" aria-hidden="true" class="hidden shrink-0 sm:block" />
    </div>
    <dd v-count-up class="font-heading text-h2-title font-bold text-foreground">{{ value }}</dd>
  </div>
</template>
