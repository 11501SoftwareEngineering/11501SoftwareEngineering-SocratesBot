<script setup lang="ts">
/**
 * 管理員刪除學生或老師的確認對話框。帳號列表和帳號詳情頁共用。
 *   學生：連帶刪除他的對話與報告；老師：連帶刪除他建立的課程
 * API：DELETE /admin/users/{id}
 *
 * 用法：<DeleteUserDialog v-model:target="deleteTarget" @deleted="…" />
 */
import { adminConsoleApi, type AdminAccountRole } from '@/api/adminConsole'
import AdminConfirmDialog from '@/components/admin/AdminConfirmDialog.vue'
import { useI18n } from 'vue-i18n'

interface DeleteTarget {
  id: string
  name: string
  role: AdminAccountRole | string
}

const { t } = useI18n()
const target = defineModel<DeleteTarget | null>('target', { default: null })
defineEmits<{ deleted: [] }>()

const description = (user: DeleteTarget) =>
  user.role === 'TEACHER'
    ? t('adminConsole.users.deleteTeacherDescription', { name: user.name })
    : t('adminConsole.users.deleteStudentDescription', { name: user.name })
</script>

<template>
  <AdminConfirmDialog
    v-model:target="target"
    :title="t('admin.deleteConfirmTitle')"
    :description="description"
    :action="(user) => adminConsoleApi.deleteUser(user.id)"
    @done="$emit('deleted')"
  />
</template>
