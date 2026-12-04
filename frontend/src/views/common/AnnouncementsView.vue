<script setup lang="ts">
/**
 * 公告首頁（未登入也看得到）。對應 Figma「Home」（node 1:9）。
 * 公告內容在 src/data/announcements.ts，不需要 API。
 * 登入後標題右邊多一顆按鈕，回到自己的首頁（學生／老師：我的課程；管理員：老師管理）。
 */
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import NewsCard from '@/components/common/NewsCard.vue'
import { Button } from '@/components/ui/button'
import { announcements } from '@/data/announcements'
import { useAuthStore } from '@/stores/auth'
import { useI18n } from 'vue-i18n'

const { t, te } = useI18n()
const authStore = useAuthStore()

/** 管理員的首頁是老師管理，其他身分都是我的課程 */
const homeLabel = computed(() =>
  authStore.userRole === 'SUPER_ADMIN'
    ? t('announcements.goToTeachers')
    : t('announcements.goToCourses'),
)

/** 是 i18n key 就翻譯，不是就照原文 */
const text = (value: string) => (te(value) ? t(value) : value)

const sorted = computed(() =>
  [...announcements].sort((a, b) => b.published_at.localeCompare(a.published_at)),
)
</script>

<template>
  <div class="mx-auto w-full max-w-[992px] px-4 py-10 sm:py-12">
    <div class="mb-5 flex flex-wrap items-center gap-x-6 gap-y-2">
      <h1 class="text-h1-title text-foreground">{{ t('announcements.title') }}</h1>
      <Button v-if="authStore.isAuthenticated" as-child size="sm" class="ml-auto">
        <RouterLink :to="{ name: authStore.homeRoute }">{{ homeLabel }}</RouterLink>
      </Button>
    </div>
    <p
      v-if="sorted.length === 0"
      role="status"
      class="rounded-2xl border border-dashed border-muted-foreground/40 px-6 py-10 text-center text-body-lg text-muted-foreground"
    >
      {{ t('announcements.empty') }}
    </p>
    <ul v-else class="space-y-5">
      <li v-for="item in sorted" :key="item.id">
        <NewsCard
          :title="text(item.title)"
          :content="text(item.content)"
          :date="item.published_at"
        />
      </li>
    </ul>
  </div>
</template>
