<script setup lang="ts">
/**
 * 問導魷 LOGO。對應 Figma 元件頁「LOGO」（node 189:572）：米白圓角底＋魷魚圖示。
 *
 * 用法：
 *   <AppLogo />              預設 130px（登入、註冊頁）
 *   <AppLogo :size="48" />   Header 用的小尺寸
 *   <AppLogo icon-only />    只有魷魚圖示、沒有底（對話泡泡頭像）
 *   <AppLogo no-background /> 大小、留白跟有底時一樣，只是不畫米白底（登入、註冊頁的白色卡片上）
 */
import { computed } from 'vue'
import logoIconUrl from '@/assets/brand/logo-icon.svg'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{ size?: number; iconOnly?: boolean; noBackground?: boolean }>(),
  {
    size: 130,
    iconOnly: false,
    noBackground: false,
  },
)

// Figma 裡圖示佔外框寬度的 58%（左右各留 22% / 20%）。用百分比：頁面用 class 改外框大小（例如手機上縮小）時圖示跟著縮
const iconWidth = computed(() => (props.iconOnly ? '100%' : '58%'))
</script>

<template>
  <div
    role="img"
    :aria-label="t('common.appName')"
    class="flex shrink-0 items-center justify-center"
    :class="!iconOnly && !noBackground && 'rounded-2xl bg-background'"
    :style="{ width: `${size}px`, height: `${size}px` }"
  >
    <img :src="logoIconUrl" alt="" :style="{ width: iconWidth }" class="h-auto" />
  </div>
</template>
