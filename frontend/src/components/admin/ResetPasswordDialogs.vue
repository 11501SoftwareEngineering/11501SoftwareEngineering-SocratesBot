<script setup lang="ts">
/**
 * 管理員重設學生／老師密碼：確認對話框 → 成功後顯示一次性初始密碼。
 * 帳號列表和帳號詳情頁共用。
 *
 * 用法：
 *   const resetTarget = ref<AdminUser | null>(null)
 *   <ResetPasswordDialogs v-model:target="resetTarget" />
 *   設定 resetTarget 就會打開確認對話框
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PasswordNoticeDialog from '@/components/common/PasswordNoticeDialog.vue'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

interface ResetTarget {
  id: string
  account_id: string
  name: string
}

const { t } = useI18n()
const queryClient = useQueryClient()

const target = defineModel<ResetTarget | null>('target', { default: null })
const error = ref('')
// 換一個對象（或關掉）時清掉上一次的錯誤訊息
watch(target, () => (error.value = ''))

const confirmOpen = computed({
  get: () => target.value !== null,
  set: (open) => {
    if (!open) target.value = null
  },
})

const notice = ref<(ResetTarget & { password: string }) | null>(null)
const noticeOpen = ref(false)

const mutation = useMutation({
  mutationFn: async (user: ResetTarget) => {
    const result = await adminConsoleApi.resetUserPassword(user.id)
    return { ...user, password: result.password }
  },
  onSuccess: (result) => {
    target.value = null
    notice.value = result
    noticeOpen.value = true
    // 「待修改密碼」標記要更新
    void queryClient.invalidateQueries({ queryKey: adminConsoleKeys.all })
  },
  onError: (err) => (error.value = getApiErrorMessage(err, t('admin.resetFailed'))),
})

function confirm() {
  if (!target.value) return
  mutation.mutate(target.value)
}
</script>

<template>
  <ConfirmDialog
    centered
    v-model:open="confirmOpen"
    :title="t('admin.resetConfirmTitle')"
    :description="t('admin.resetConfirmDescription', { name: target?.name ?? '' })"
    :confirm-text="t('admin.reset')"
    :loading="mutation.isPending.value"
    :error="error"
    @confirm="confirm"
  />

  <PasswordNoticeDialog
    v-if="notice"
    v-model:open="noticeOpen"
    :title="t('password.reset')"
    :account="notice.account_id"
    :name="notice.name"
    :name-label="t('adminConsole.users.nameLabel')"
    :password="notice.password"
  />
</template>
