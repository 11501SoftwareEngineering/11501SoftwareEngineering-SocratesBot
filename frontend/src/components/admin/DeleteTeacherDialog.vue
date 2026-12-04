<script setup lang="ts">
/**
 * 管理員刪除老師帳號的確認對話框。帳號列表（老師分頁）和老師的帳號詳情頁共用。
 * 刪除老師會連帶刪除他建立的課程（有其他授課老師的課程保留）。
 * API：DELETE /admin/teachers/{id}
 *
 * 用法：
 *   const deleteTarget = ref<AdminUser | null>(null)
 *   <DeleteTeacherDialog v-model:target="deleteTarget" @deleted="…" />
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { adminApi, adminKeys } from '@/api/admin'
import { adminConsoleKeys } from '@/api/adminConsole'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

interface DeleteTarget {
  id: string
  name: string
}

const { t } = useI18n()
const queryClient = useQueryClient()

const target = defineModel<DeleteTarget | null>('target', { default: null })
const emit = defineEmits<{ deleted: [] }>()
const error = ref('')
watch(target, () => (error.value = ''))

const open = computed({
  get: () => target.value !== null,
  set: (value) => {
    if (!value) target.value = null
  },
})

const mutation = useMutation({
  mutationFn: (id: string) => adminApi.deleteTeacher(id),
  onSuccess: () => {
    target.value = null
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
    void queryClient.invalidateQueries({ queryKey: adminKeys.teachers })
    emit('deleted')
  },
  onError: (err) => (error.value = getApiErrorMessage(err, t('errors.deleteFailed'))),
})
</script>

<template>
  <ConfirmDialog
    centered
    v-model:open="open"
    :title="t('admin.deleteConfirmTitle')"
    :description="t('admin.deleteConfirmDescription', { name: target?.name ?? '' })"
    :confirm-text="t('common.ok')"
    destructive
    :loading="mutation.isPending.value"
    :error="error"
    @confirm="target && mutation.mutate(target.id)"
  />
</template>
