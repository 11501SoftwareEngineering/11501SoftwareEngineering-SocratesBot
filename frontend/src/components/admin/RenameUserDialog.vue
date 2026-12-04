<script setup lang="ts">
/**
 * 管理員修改學生／老師姓名。帳號列表和帳號詳情頁共用。
 *
 * 用法：
 *   const renameTarget = ref<AdminUser | null>(null)
 *   <RenameUserDialog v-model:target="renameTarget" />
 *   設定 renameTarget 就會打開對話框
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import FormDialog from '@/components/common/FormDialog.vue'
import FormField from '@/components/common/FormField.vue'
import { Input } from '@/components/ui/input'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

interface RenameTarget {
  id: string
  name: string
}

const { t } = useI18n()
const queryClient = useQueryClient()

const target = defineModel<RenameTarget | null>('target', { default: null })
const name = ref('')
const fieldError = ref('')
const formError = ref('')

// 打開時帶入目前的姓名，並清掉上一次的錯誤
watch(target, (user) => {
  name.value = user?.name ?? ''
  fieldError.value = ''
  formError.value = ''
})

const open = computed({
  get: () => target.value !== null,
  set: (value) => {
    if (!value) target.value = null
  },
})

const mutation = useMutation({
  mutationFn: ({ id, newName }: { id: string; newName: string }) =>
    adminConsoleApi.renameUser(id, newName),
  onSuccess: () => {
    target.value = null
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
  },
  onError: (err) =>
    (formError.value = getApiErrorMessage(err, t('adminConsole.users.renameFailed'))),
})

function submit() {
  if (!target.value) return
  const newName = name.value.trim()
  fieldError.value = newName ? '' : t('auth.nameRequired')
  formError.value = ''
  if (fieldError.value) return
  mutation.mutate({ id: target.value.id, newName })
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('adminConsole.users.renameTitle')"
    :submit-text="t('common.save')"
    :loading="mutation.isPending.value"
    :error="formError"
    @submit="submit"
  >
    <FormField v-slot="field" :label="t('adminConsole.users.nameLabel')" :error="fieldError">
      <Input v-model="name" v-bind="field" :id="field.id" autocomplete="off" maxlength="128" />
    </FormField>
  </FormDialog>
</template>
