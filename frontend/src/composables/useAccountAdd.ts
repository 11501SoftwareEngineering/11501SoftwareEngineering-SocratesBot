import { reactive, ref, shallowRef } from 'vue'
import { useMutation } from '@tanstack/vue-query'
import { translate } from '@/i18n'
import { getApiErrorMessage } from '@/lib/utils'

/**
 * 「輸入帳號 → 先請後端檢查 → 確認視窗 → 送出」的新增流程（新增助教、新增學生），
 * 搭配 <AccountAddForm> 和 <ConfirmDialog> 使用。
 *
 *   const addTa = useAccountAdd({
 *     check: (account) => coursesApi.addTa(courseId, account, perms, { check: true }),
 *     submit: (account) => coursesApi.addTa(courseId, account, perms),
 *     onAdded: refreshMembers,
 *     errorText: t('course.addTaFailed'),
 *   })
 *
 *   <AccountAddForm v-model="addTa.account" :error="addTa.error" :pending="addTa.checking" @submit="addTa.ask()" />
 *   <ConfirmDialog v-model:open="addTa.confirmOpen" :loading="addTa.submitting" :error="addTa.error"
 *     @confirm="addTa.submit()">姓名：{{ addTa.checked?.name }}</ConfirmDialog>
 *
 * - 檢查的結果（例如姓名）放在 checked，給確認視窗顯示
 * - 檢查或送出失敗時，錯誤訊息放在 error（表單下方、確認視窗裡都可以顯示）
 * - 送出成功後關掉確認視窗、清空帳號
 *
 * 回傳的是 reactive 物件，template 裡不用加 .value。
 */
export function useAccountAdd<R>(options: {
  check: (account: string) => Promise<R>
  submit: (account: string) => Promise<unknown>
  onAdded?: () => unknown
  errorText: string
}) {
  const account = ref('')
  const checked = shallowRef<R | null>(null)
  const error = ref('')
  const confirmOpen = ref(false)
  const onError = (err: unknown) => (error.value = getApiErrorMessage(err, options.errorText))

  const checkMutation = useMutation({
    mutationFn: (value: string) => options.check(value),
    onSuccess: (result) => {
      checked.value = result
      confirmOpen.value = true
    },
    onError,
  })
  const submitMutation = useMutation({
    mutationFn: (value: string) => options.submit(value),
    onSuccess: async () => {
      confirmOpen.value = false
      account.value = ''
      await options.onAdded?.()
    },
    onError,
  })

  /** 按下新增：沒填帳號就提示，有填就先請後端檢查 */
  function ask() {
    const value = account.value.trim()
    error.value = value ? '' : translate('course.accountRequired')
    if (!error.value) checkMutation.mutate(value)
  }

  /** 確認視窗按下確認 */
  function submit() {
    error.value = ''
    submitMutation.mutate(account.value.trim())
  }

  return reactive({
    account,
    checked,
    error,
    confirmOpen,
    checking: checkMutation.isPending,
    submitting: submitMutation.isPending,
    ask,
    submit,
  })
}
