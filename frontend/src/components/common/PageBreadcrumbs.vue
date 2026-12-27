<script setup lang="ts">
/**
 * 麵包屑：「我的課程 / 課程名稱 /」。對應 Figma 元件頁「TOP」（node 1169:3313）的 Header：
 * 每一項是文字連結元件（TextLink，底線），後面都有「/」（包含最後一項），項目之間 10px。
 *
 * 手機（sm 以下）改成 App 常見的「‹ 上一層」返回連結：只留最後一個有連結的項目，
 * 整串麵包屑在小螢幕上常折成兩行、佔掉標題上方的空間，而手機使用者要的通常只是回上一頁。
 *
 * 用法：
 *   <PageBreadcrumbs :items="[{ label: '我的課程', to: { name: 'StudentCourses' } }, { label: '公民思辨' }]" />
 */
import { computed } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { ChevronDownIcon } from '@/components/icons'
import TextLink from '@/components/common/TextLink.vue'

const { t } = useI18n()

const props = defineProps<{
  items: { label: string; to?: RouteLocationRaw }[]
}>()

/** 手機上的返回連結：最後一個有連結的項目 */
const parent = computed(() => [...props.items].reverse().find((item) => item.to))
</script>

<template>
  <nav :aria-label="t('common.breadcrumb')">
    <ol
      class="flex flex-wrap items-center gap-2.5 text-header text-muted-foreground"
      :class="parent && 'max-sm:hidden'"
    >
      <li v-for="(item, i) in items" :key="i" class="flex items-center gap-2.5">
        <TextLink v-if="item.to" :to="item.to">{{ item.label }}</TextLink>
        <span v-else>{{ item.label }}</span>
        <span aria-hidden="true">/</span>
      </li>
    </ol>
    <TextLink v-if="parent?.to" :to="parent.to" class="inline-flex items-center gap-1 sm:hidden">
      <ChevronDownIcon class="size-5 rotate-90" />{{ parent.label }}
    </TextLink>
  </nav>
</template>
