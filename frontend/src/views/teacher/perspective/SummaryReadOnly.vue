<script setup lang="ts">
/**
 * 全班觀點 →「摘要審閱」的唯讀畫面：發布中的版本，或從版本選單選的舊版（old）。
 * 版本選單由外面用 #version 放進來。
 * 發布後不能直接改，要先按「編輯」（PerspectiveView 換成 SummaryReviewTab）；版本右邊的按鈕由外面用 #actions 放進來。
 */
import type { ClassSummary } from '@/api/summaries'
import StatusTag from '@/components/common/StatusTag.vue'
import SummaryContent from './SummaryContent.vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
defineProps<{ summary: ClassSummary; old?: boolean }>()
</script>

<template>
  <div class="flex min-w-0 flex-col gap-4 [overflow-wrap:anywhere]">
    <div class="flex flex-wrap items-center gap-4 text-body-lg text-foreground">
      <StatusTag :tone="old ? 'secondary' : 'primary'">{{
        old ? t('perspective.oldVersion') : t('perspective.versionStatus.published')
      }}</StatusTag>
      <slot name="version" />
      <div v-if="$slots.actions" class="ml-auto flex flex-wrap justify-end gap-3">
        <slot name="actions" />
      </div>
    </div>
    <SummaryContent :summary="summary" />
  </div>
</template>
