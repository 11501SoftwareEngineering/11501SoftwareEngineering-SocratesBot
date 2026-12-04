<script setup lang="ts">
/**
 * 管理員新增老師帳號（帳號管理的「老師」分頁）：輸入帳號和姓名 → 後端產生一次性初始密碼 → 顯示給管理員。
 * API：POST /admin/teachers
 *
 * 用法：<CreateTeacherDialog v-model:open="createOpen" />
 */
import { reactive, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { adminApi, adminKeys, type TeacherPasswordResponse } from '@/api/admin'
import { adminConsoleKeys } from '@/api/adminConsole'
import FormDialog from '@/components/common/FormDialog.vue'
import FormField from '@/components/common/FormField.vue'
import PasswordNoticeDialog from '@/components/common/PasswordNoticeDialog.vue'
import { Input } from '@/components/ui/input'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const queryClient = useQueryClient()

const open = defineModel<boolean>('open', { default: false })
const form = reactive({ account: '', name: '' })
const errors = reactive({ account: '', name: '', form: '' })

watch(open, (value) => {
  if (!value) return
  Object.assign(form, { account: '', name: '' })
  Object.assign(errors, { account: '', name: '', form: '' })
})

const notice = ref<TeacherPasswordResponse | null>(null)
const noticeOpen = ref(false)

const mutation = useMutation({
  mutationFn: () =>
    adminApi.createTeacher({ account_id: form.account.trim(), name: form.name.trim() }),
  onSuccess: (result) => {
    open.value = false
    notice.value = result
    noticeOpen.value = true
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
    void queryClient.invalidateQueries({ queryKey: adminKeys.teachers })
  },
  onError: (err) => (errors.form = getApiErrorMessage(err, t('admin.createFailed'))),
})

function submit() {
  errors.account = form.account.trim() ? '' : t('auth.accountNameRequired')
  errors.name = form.name.trim() ? '' : t('admin.nameRequired')
  errors.form = ''
  if (errors.account || errors.name) return
  mutation.mutate()
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="t('admin.createTitle')"
    :loading="mutation.isPending.value"
    :error="errors.form"
    @submit="submit"
  >
    <FormField
      v-slot="field"
      :label="t('auth.accountName')"
      :hint="t('admin.accountHint')"
      :error="errors.account"
    >
      <Input v-model="form.account" v-bind="field" :id="field.id" autocomplete="off" />
    </FormField>
    <FormField
      v-slot="field"
      :label="t('password.teacherName')"
      :hint="t('admin.nameHint')"
      :error="errors.name"
    >
      <Input v-model="form.name" v-bind="field" :id="field.id" autocomplete="off" />
    </FormField>
  </FormDialog>

  <PasswordNoticeDialog
    v-if="notice"
    v-model:open="noticeOpen"
    :title="t('password.created')"
    :account="notice.account_id"
    :name="notice.name"
    :password="notice.password"
  />
</template>
