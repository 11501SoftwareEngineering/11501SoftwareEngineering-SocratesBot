<script setup lang="ts">
/**
 * 管理員新增學生或老師帳號（帳號管理的「學生」「老師」分頁）：
 * 輸入帳號和姓名 → 後端產生一次性初始密碼 → 顯示給管理員。標題和說明文字依 role 切換。
 * API：POST /admin/users
 *
 * 用法：<CreateUserDialog v-model:open="createOpen" role="USER" />
 */
import { computed, reactive, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import {
  adminConsoleApi,
  adminConsoleKeys,
  type AdminAccountRole,
  type AdminUserCreated,
} from '@/api/adminConsole'
import FormDialog from '@/components/common/FormDialog.vue'
import FormField from '@/components/common/FormField.vue'
import PasswordNoticeDialog from '@/components/common/PasswordNoticeDialog.vue'
import { Input } from '@/components/ui/input'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const queryClient = useQueryClient()

const props = defineProps<{ role: AdminAccountRole }>()
const open = defineModel<boolean>('open', { default: false })

/** 學生和老師只差在畫面上的文字 */
const text = computed(() =>
  props.role === 'TEACHER'
    ? {
        title: t('admin.createTitle'),
        accountHint: t('admin.accountHint'),
        name: t('password.teacherName'),
        nameHint: t('admin.nameHint'),
        nameRequired: t('admin.nameRequired'),
      }
    : {
        title: t('adminConsole.users.createStudentTitle'),
        accountHint: t('adminConsole.users.studentAccountHint'),
        name: t('adminConsole.users.studentName'),
        nameHint: t('adminConsole.users.studentNameHint'),
        nameRequired: t('adminConsole.users.studentNameRequired'),
      },
)
const form = reactive({ account: '', name: '' })
const errors = reactive({ account: '', name: '', form: '' })

watch(open, (value) => {
  if (!value) return
  Object.assign(form, { account: '', name: '' })
  Object.assign(errors, { account: '', name: '', form: '' })
})

const notice = ref<AdminUserCreated | null>(null)
const noticeOpen = ref(false)

const mutation = useMutation({
  mutationFn: () =>
    adminConsoleApi.createUser({
      account_id: form.account.trim(),
      name: form.name.trim(),
      role: props.role,
    }),
  onSuccess: (result) => {
    open.value = false
    notice.value = result
    noticeOpen.value = true
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
  },
  onError: (err) => (errors.form = getApiErrorMessage(err, t('admin.createFailed'))),
})

function submit() {
  errors.account = form.account.trim() ? '' : t('auth.accountNameRequired')
  errors.name = form.name.trim() ? '' : text.value.nameRequired
  errors.form = ''
  if (errors.account || errors.name) return
  mutation.mutate()
}
</script>

<template>
  <FormDialog
    v-model:open="open"
    :title="text.title"
    :loading="mutation.isPending.value"
    :error="errors.form"
    @submit="submit"
  >
    <FormField
      v-slot="field"
      :label="t('auth.accountName')"
      :hint="text.accountHint"
      :error="errors.account"
    >
      <Input
        v-model="form.account"
        v-bind="field"
        :id="field.id"
        autocomplete="off"
        autocapitalize="none"
        maxlength="64"
      />
    </FormField>
    <FormField v-slot="field" :label="text.name" :hint="text.nameHint" :error="errors.name">
      <Input v-model="form.name" v-bind="field" :id="field.id" autocomplete="off" maxlength="128" />
    </FormField>
  </FormDialog>

  <PasswordNoticeDialog
    v-if="notice"
    v-model:open="noticeOpen"
    :title="t('password.created')"
    :account="notice.account_id"
    :name="notice.name"
    :password="notice.password"
    :name-label="notice.role === 'TEACHER' ? undefined : t('adminConsole.users.studentName')"
  />
</template>
