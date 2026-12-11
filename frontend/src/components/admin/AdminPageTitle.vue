<script setup lang="ts">
/**
 * 管理員頁面的標題：麵包屑（選填）→ 標題 → 說明（選填）。
 * 標題字級跟帳號管理、課程管理列表的標題一樣（text-h1-title），
 * 所以在左側選單之間切換時，每一頁的標題大小都相同。
 *
 * 用法：
 *   <AdminPageTitle :title="course.name" :breadcrumbs="[{ label: '課程管理', to: { name: 'AdminCourses' } }]">
 *     <template #after-title><StatusTag>…</StatusTag></template>
 *   </AdminPageTitle>
 */
import type { RouteLocationRaw } from 'vue-router'
import PageBreadcrumbs from '@/components/common/PageBreadcrumbs.vue'

defineProps<{
  title: string
  breadcrumbs?: { label: string; to?: RouteLocationRaw }[]
  description?: string | null
}>()
</script>

<template>
  <header class="mb-2 flex flex-col gap-2">
    <PageBreadcrumbs v-if="breadcrumbs?.length" :items="breadcrumbs" />
    <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
      <h1 class="text-h1-title text-foreground">{{ title }}</h1>
      <slot name="after-title" />
    </div>
    <p v-if="description" class="text-body-lg text-muted-foreground">{{ description }}</p>
  </header>
</template>
