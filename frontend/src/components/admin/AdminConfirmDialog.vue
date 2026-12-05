<script setup lang="ts" generic="T">
/**
 * 管理員「做了就回不去」的操作（刪帳號、刪課程、退出課程）共用的確認對話框。
 * target 有值就打開；確認後執行 action，成功就關掉、重新整理管理員的資料，並送出 done。
 *
 * 用法：
 *   const removeTarget = ref<AdminCourseMember | null>(null)
 *   <AdminConfirmDialog
 *     v-model:target="removeTarget"
 *     :title="t('…')"
 *     :description="(m) => t('…', { name: m.user.name })"
 *     :confirm-text="t('…')"
 *     :action="(m) => adminConsoleApi.removeCourseMember(courseId, m.user.id)"
 *   />
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { adminConsoleKeys } from '@/api/adminConsole'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const props = defineProps<{
  title: string
  description: (target: T) => string
  confirmText?: string
  action: (target: T) => Promise<unknown>
}>()
const target = defineModel<T | null>('target', { default: null })
const emit = defineEmits<{ done: [target: T] }>()

const { t } = useI18n()
const queryClient = useQueryClient()
const error = ref('')
watch(target, () => (error.value = ''))

const open = computed({
  get: () => target.value !== null,
  set: (value) => {
    if (!value) target.value = null
  },
})

const mutation = useMutation({
  mutationFn: (value: T) => props.action(value),
  onSuccess: (_result, value) => {
    target.value = null
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
    emit('done', value)
  },
  onError: (err) => (error.value = getApiErrorMessage(err, t('errors.deleteFailed'))),
})
</script>

<template>
  <ConfirmDialog
    centered
    v-model:open="open"
    :title="title"
    :description="target === null ? '' : description(target)"
    :confirm-text="confirmText ?? t('common.ok')"
    destructive
    :loading="mutation.isPending.value"
    :error="error"
    @confirm="target !== null && mutation.mutate(target)"
  />
</template>
