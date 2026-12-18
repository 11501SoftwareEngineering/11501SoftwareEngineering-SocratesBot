<script lang="ts">
import type { InjectionKey } from 'vue'
/** FormDialog 會 provide 'dialog'：標籤用 Figma 對話框的 32px 粗體、寬 165px 靠左，提示 22px */
export const FORM_FIELD_LAYOUT: InjectionKey<'page' | 'dialog'> = Symbol('form-field-layout')
</script>

<script setup lang="ts">
/**
 * 表單欄位：左邊粗體標籤「帳號：」，右邊輸入框，下面右對齊顯示提示或錯誤訊息。
 * 對應 Figma 登入、註冊、新增課程等畫面的欄位排法；手機寬度時標籤會換到輸入框上面。
 * 加 inline 時手機上也維持「標籤在左、輸入框在右」（Figma 手機版登入頁 node 429:1405）。
 * 出現新的錯誤訊息時，欄位會左右搖一下（useTactile 的 shake，減少動態時不動）。
 *
 * 用法（slot 會給你 id 和 aria 屬性，綁到輸入框上）：
 *   <FormField label="帳號" hint="英文或數字" :error="errors.account">
 *     <template #default="field">
 *       <Input v-model="account" v-bind="field" :id="field.id" autocomplete="username" />
 *     </template>
 *   </FormField>
 */
import { computed, inject, nextTick, ref, useId, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { shake } from '@/composables/useTactile'

const { t, locale } = useI18n()

const props = defineProps<{
  label: string
  hint?: string
  error?: string
  /** 標籤要不要跟輸入框頂端對齊（多行輸入框用） */
  alignTop?: boolean
  /** 手機上也把標籤放在輸入框左邊 */
  inline?: boolean
}>()

const layout = inject(FORM_FIELD_LAYOUT, 'page')
/**
 * Figma 的標籤寬度是照中文標籤設計的；其他語言的標籤比較長（例如 Benutzername、アカウント名），
 * 擠在固定寬度裡會被截斷，所以改成標籤在輸入框上面
 */
const stacked = computed(() => !locale.value.startsWith('zh'))
const id = useId()
const messageId = `${id}-message`
const message = computed(() => props.error || props.hint)
const fieldAttrs = computed(() => ({
  id,
  'aria-invalid': props.error ? true : undefined,
  'aria-describedby': message.value ? messageId : undefined,
}))

const root = ref<HTMLElement | null>(null)
/** 錯誤訊息變成新的內容（例如按送出才驗證失敗）：搖一下欄位裡的輸入框 */
watch(
  () => props.error,
  (error, previous) => {
    if (!error || error === previous) return
    void nextTick(() => shake(root.value?.querySelector<HTMLElement>('input, textarea, select')))
  },
)
</script>

<template>
  <div
    ref="root"
    class="grid gap-x-3 gap-y-1"
    :class="
      stacked
        ? layout === 'dialog' && '[&_input]:h-[63px]'
        : layout === 'dialog'
          ? 'gap-x-0 [&_input]:h-[63px] sm:grid-cols-[var(--form-label-width,165px)_1fr]'
          : inline
            ? 'grid-cols-[auto_1fr] sm:grid-cols-[9rem_1fr]'
            : 'sm:grid-cols-[9rem_1fr]'
    "
  >
    <label
      :for="id"
      class="font-bold text-foreground"
      :class="[
        stacked
          ? 'text-header'
          : [
              layout === 'dialog' ? 'text-h1-title' : 'text-header sm:text-right',
              alignTop ? 'sm:pt-3' : 'sm:self-center',
              inline && !alignTop && 'self-center',
            ],
      ]"
    >
      {{ stacked ? label : t('common.labelColon', { label }) }}
    </label>
    <slot v-bind="fieldAttrs" />
    <p
      v-if="message"
      :id="messageId"
      :role="error ? 'alert' : undefined"
      class="text-right"
      :class="[
        !stacked && 'sm:col-start-2',
        layout === 'dialog' ? 'text-header' : 'text-body',
        error ? 'text-destructive' : 'text-muted-foreground',
        // 對話框排法（登入、註冊卡片）在手機上只有一欄，這裡不能指定第 2 欄，
        // 不然有錯誤訊息的欄位會自己多長出一欄，標籤跑到輸入框左邊、訊息被擠到折行
        inline && !stacked && layout !== 'dialog' && 'col-start-2',
      ]"
    >
      {{ message }}
    </p>
  </div>
</template>
