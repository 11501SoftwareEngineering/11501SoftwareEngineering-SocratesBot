<script setup lang="ts">
/**
 * 觀點群組卡片。對應 Figma 元件「Card_Perspective」：
 *   圓點＋群組名稱，右邊「檢視報告↗」（老師才有）
 *   條件說明
 *   大數字人數 + 「/12 (25%)」（人數顯示時從 0 數上去，v-count-up）
 */
import type { RouteLocationRaw } from 'vue-router'
import CardLink from '@/components/common/CardLink.vue'
import { cardClass } from '@/lib/ui'
import { vCountUp } from '@/composables/useTactile'
import { groupColor } from './colors'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

defineProps<{
  name: string
  conditions: string
  reasons?: string[]
  differences?: string[]
  count: number
  total: number
  percentage: number
  index: number
  /** 老師：連到「學生報告」並套用這個群組的 tag */
  to?: RouteLocationRaw
}>()
</script>

<template>
  <article :class="[cardClass, 'flex flex-col gap-2 p-4']">
    <div class="flex items-center justify-between gap-3">
      <h3
        class="flex min-w-0 items-center gap-3 font-heading text-h2-title font-bold text-foreground"
      >
        <span
          class="size-4 shrink-0 rounded-full"
          :style="{ backgroundColor: groupColor(index) }"
          aria-hidden="true"
        />
        <span class="truncate" :title="name">{{ name }}</span>
      </h3>
      <CardLink v-if="to" :to="to" :aria-label="t('report.viewGroupAria', { name })">{{
        t('report.viewGroupReports')
      }}</CardLink>
    </div>
    <p class="text-body-lg text-muted-foreground">{{ conditions }}</p>
    <div v-if="reasons?.length" class="border-t border-border pt-2">
      <h4 class="font-bold text-foreground">{{ t('report.groupReasons') }}</h4>
      <ul class="list-disc space-y-1 pl-5 text-body text-muted-foreground">
        <li v-for="(reason, i) in reasons" :key="i">{{ reason }}</li>
      </ul>
    </div>
    <slot />
    <div v-if="differences?.length" class="border-t border-border pt-2">
      <h4 class="font-bold text-foreground">{{ t('report.groupDifferences') }}</h4>
      <ul class="list-disc space-y-1 pl-5 text-body text-muted-foreground">
        <li v-for="(difference, i) in differences" :key="i">{{ difference }}</li>
      </ul>
    </div>
    <p class="text-foreground">
      <span v-count-up class="text-h1-title">{{ count }}</span>
      <span class="ml-1 text-body-lg text-muted-foreground">/{{ total }} ({{ percentage }}%)</span>
    </p>
  </article>
</template>
