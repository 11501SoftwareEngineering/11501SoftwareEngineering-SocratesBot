<script setup lang="ts">
/**
 * 頁面上方：麵包屑 → 大標題（40px）→ 說明。對應 Figma 各頁的「TOP」區塊。
 *
 * 用法：
 *   <PageTitle :breadcrumbs="[{ label: '我的課程', to: { name: 'StudentCourses' } }]" title="哲學概論"
 *     description="從日常問題出發…">
 *     <template #after-title>（標題右邊的東西，例如課程代碼、草稿標籤）</template>
 *   </PageTitle>
 *
 * alignBaseline：標題和右邊的文字照基線（字的底部）對齊，例如學生課程頁的「授課教師」。
 * 沒設定時維持垂直置中。
 */
import type { RouteLocationRaw } from 'vue-router'
import PageBreadcrumbs from '@/components/common/PageBreadcrumbs.vue'

defineProps<{
  title: string
  breadcrumbs?: { label: string; to?: RouteLocationRaw }[]
  description?: string | null
  alignBaseline?: boolean
}>()
</script>

<template>
  <header class="flex flex-col gap-2">
    <PageBreadcrumbs v-if="breadcrumbs?.length" :items="breadcrumbs" />
    <div
      class="flex flex-wrap gap-x-6 gap-y-2"
      :class="alignBaseline ? 'items-baseline' : 'items-center'"
    >
      <h1 class="text-page-title text-foreground">{{ title }}</h1>
      <slot name="after-title" />
    </div>
    <p v-if="description" class="text-header text-muted-foreground">{{ description }}</p>
  </header>
</template>
