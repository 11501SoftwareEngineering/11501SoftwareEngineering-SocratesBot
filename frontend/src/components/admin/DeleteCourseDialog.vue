<script setup lang="ts">
/**
 * 管理員刪除課程的確認對話框（連帶刪除活動、對話、報告、成員）。課程列表和課程詳情頁共用。
 * API：DELETE /admin/courses/{id}
 *
 * 用法：<DeleteCourseDialog v-model:target="deleteTarget" @deleted="…" />
 */
import { adminConsoleApi } from '@/api/adminConsole'
import AdminConfirmDialog from '@/components/admin/AdminConfirmDialog.vue'
import { useI18n } from 'vue-i18n'

interface DeleteTarget {
  id: string
  name: string
}

const { t } = useI18n()
const target = defineModel<DeleteTarget | null>('target', { default: null })
defineEmits<{ deleted: [] }>()
</script>

<template>
  <AdminConfirmDialog
    v-model:target="target"
    :title="t('adminConsole.course.deleteConfirmTitle')"
    :description="
      (course) => t('adminConsole.course.deleteConfirmDescription', { name: course.name })
    "
    :action="(course) => adminConsoleApi.deleteCourse(course.id)"
    @done="$emit('deleted')"
  />
</template>
