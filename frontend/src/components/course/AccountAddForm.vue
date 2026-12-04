<script setup lang="ts">
/**
 * 用帳號新增成員的表單（新增助教、新增學生）。對應 Figma「P10-2_Teacher_Course」助教管理上方：
 *   左邊帳號輸入框，右邊「👤＋ 助教」按鈕；錯誤訊息在下方
 * 流程邏輯在 useAccountAdd。
 */
import { useId } from 'vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { UserPlus } from '@lucide/vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

defineProps<{
  /** 輸入框的名稱（只給螢幕報讀器，例如「助教帳號」） */
  label: string
  /** 按鈕文字（例如「助教」「學生」） */
  buttonText: string
  error?: string
  /** 檢查中：按鈕不能再按 */
  pending?: boolean
}>()
const account = defineModel<string>({ default: '' })
defineEmits<{ submit: [] }>()
const id = useId()
</script>

<template>
  <form class="flex flex-col gap-1" @submit.prevent="$emit('submit')">
    <div class="flex items-center gap-3">
      <label :for="id" class="sr-only">{{ label }}</label>
      <Input
        :id="id"
        v-model="account"
        :placeholder="t('course.accountPlaceholder')"
        autocomplete="off"
        class="h-9 flex-1 rounded-2xl bg-card"
        :aria-invalid="!!error"
      />
      <Button type="submit" :disabled="pending"
        ><UserPlus class="size-6" aria-hidden="true" /> {{ buttonText }}</Button
      >
    </div>
    <p v-if="error" role="alert" class="text-body text-destructive">{{ error }}</p>
  </form>
</template>
