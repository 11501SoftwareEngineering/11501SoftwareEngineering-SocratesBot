<script setup lang="ts">
/**
 * 管理員列表的分頁：「上一頁｜第 2 / 5 頁，共 93 筆｜下一頁」。
 * 只有一頁時不顯示。page 從 1 開始（跟後端一樣）。
 * 頁碼超過總頁數（例如刪掉最後一頁的最後一筆）時，自動改成最後一頁。
 *
 * 用法：<AdminPagination v-model:page="page" :total="data.total" :page-size="data.page_size" />
 */
import { computed, watch } from 'vue'
import { Button } from '@/components/ui/button'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{ total: number; pageSize: number }>()
const page = defineModel<number>('page', { required: true })

const pages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
watch(
  [page, pages],
  () => {
    if (page.value > pages.value) page.value = pages.value
  },
  { immediate: true },
)
</script>

<template>
  <nav
    v-if="pages > 1"
    :aria-label="t('adminConsole.pagination.label')"
    class="mt-6 flex items-center justify-center gap-4"
  >
    <Button variant="secondary" size="sm" :disabled="page <= 1" @click="page = page - 1">
      {{ t('adminConsole.pagination.prev') }}
    </Button>
    <span class="text-body-lg text-muted-foreground" aria-live="polite">
      {{ t('adminConsole.pagination.page', { page, pages, total }) }}
    </span>
    <Button variant="secondary" size="sm" :disabled="page >= pages" @click="page = page + 1">
      {{ t('adminConsole.pagination.next') }}
    </Button>
  </nav>
</template>
