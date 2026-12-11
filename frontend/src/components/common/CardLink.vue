<script setup lang="ts">
/**
 * 卡片上的文字連結：主色深的字＋箭頭。對應 Figma「進入課程↗」「檢視觀點↗」「開始探究 →」。
 * stretched：整張卡片都可以點（連結的點擊範圍撐滿最近的 relative 父層）；沒有 stretched 時觸控裝置上可點範圍至少 44px（.touch-target）。
 * 手機上文字太長（例如德文）可以換行、靠右對齊，不會撐出卡片；sm 以上維持一行。
 */
import type { RouteLocationRaw } from 'vue-router'

withDefaults(defineProps<{ to: RouteLocationRaw; arrow?: '↗' | '→'; stretched?: boolean }>(), {
  arrow: '↗',
})
</script>

<template>
  <RouterLink
    :to="to"
    class="max-w-full shrink-0 rounded text-right font-heading text-h2-title text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:whitespace-nowrap"
    :class="stretched ? 'after:absolute after:inset-0 after:rounded-2xl' : 'touch-target'"
    ><slot /><span aria-hidden="true">{{ arrow === '→' ? ' →' : '↗' }}</span></RouterLink
  >
</template>
