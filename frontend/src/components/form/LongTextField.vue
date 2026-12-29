<script setup lang="ts">
/**
 * 多行文字欄位。對應 Figma 元件頁「Textarea」（node 758:2358）：
 *   head：標題 H4 20px，右邊可選的動作（↻ 圖示 20px + 16px 主色_深文字，例如「重新產生」）
 *   box：最小高 96（依內容長高，最高半個螢幕）、圓角 8、內距 16/12、背景色 #F7F6F2、外框 #EBE9E1、內陰影（凹陷）
 *     - Error：外框 1.5px 點綴色
 *     - Disabled（唯讀，例如已發布的活動）：外框輔色、沒有內陰影
 *   foot：左邊提示／錯誤文字（16px，錯誤用點綴色_深），右邊字數「0 / 6000」
 *
 * 用法：
 *   <LongTextField v-model="text" label="開場白" action-label="重新產生" @action="regenerate" />
 */
import { computed, defineAsyncComponent, nextTick, onMounted, ref, useId, watch } from 'vue'
import { useEventListener } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { RefreshIcon, SpinnerIcon } from '@/components/icons'
import MarkdownText from '@/components/common/MarkdownText.vue'

const MarkdownEditor = defineAsyncComponent(() => import('./MarkdownEditor.vue'))

const props = defineProps<{
  inputId?: string
  label: string
  /** 標題只給螢幕閱讀器（畫面上已經有標題時用） */
  hideLabel?: boolean
  hint?: string
  maxlength?: number
  rows?: number
  readonly?: boolean
  disabled?: boolean
  error?: string
  placeholder?: string
  /** 標題右邊的動作文字（Figma showAction）；按下去觸發 action 事件 */
  actionLabel?: string
  actionAriaLabel?: string
  actionPending?: boolean
  markdown?: boolean
}>()
const emit = defineEmits<{ action: [] }>()
const value = defineModel<string>({ default: '' })
const generatedId = useId()
const id = props.inputId ?? generatedId
// 防呆：外面傳 null 進來也不會壞
const count = computed(() => value.value?.length ?? 0)
const locked = computed(() => props.readonly || props.disabled)
const footText = computed(() => props.error || props.hint)
const describedBy = computed(() => (footText.value || props.maxlength ? `${id}-foot` : undefined))
const { t } = useI18n()
const mode = ref<'rich' | 'source' | 'preview'>('rich')
const tabbed = computed(() => !!props.markdown && !locked.value)
const showSource = computed(() => !tabbed.value || mode.value === 'source')
const showRich = computed(() => tabbed.value && mode.value === 'rich')
const showPreview = computed(() => tabbed.value && mode.value === 'preview')
const tabClass = (active: boolean) => [
  '-mb-px border-b-2 px-1 pb-2 text-body outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50',
  active
    ? 'border-foreground text-foreground'
    : 'border-transparent text-muted-foreground hover:text-foreground',
]

/**
 * 依內容長高：先縮回再量 scrollHeight。最矮 96px（Figma），最高半個螢幕（max-h），再多就在框內捲動，
 * 手機上一個欄位不會比畫面還高。量不到高度時（還沒排版、單元測試的 jsdom）維持原本的高度
 */
const textarea = ref<HTMLTextAreaElement>()
function resize() {
  const el = textarea.value
  if (!el) return
  el.style.height = 'auto'
  if (el.scrollHeight) el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`
  else el.style.height = ''
}
watch([value, mode], () => void nextTick(resize))
onMounted(resize)
// 視窗變寬變窄（手機轉橫向）會改變換行，高度要重算
useEventListener('resize', resize)
</script>

<template>
  <div class="flex flex-col gap-2">
    <div
      class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1"
      :class="hideLabel && !actionLabel && 'hidden'"
    >
      <label
        :for="id"
        class="text-[20px] font-medium leading-none text-foreground"
        :class="hideLabel && 'sr-only'"
        >{{ label }}</label
      >
      <button
        v-if="actionLabel && !readonly"
        type="button"
        class="flex items-center gap-1 rounded text-body text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"
        :disabled="disabled || actionPending"
        :aria-label="actionAriaLabel"
        @click="emit('action')"
      >
        <SpinnerIcon v-if="actionPending" class="size-5 animate-spin" />
        <RefreshIcon v-else class="size-5" />
        {{ actionLabel }}
      </button>
    </div>
    <label v-if="hideLabel && !actionLabel" :for="id" class="sr-only">{{ label }}</label>
    <div v-if="tabbed" role="group" :aria-label="label" class="flex gap-4 border-b border-border">
      <button
        type="button"
        :class="tabClass(mode === 'source')"
        :aria-pressed="mode === 'source'"
        @click="mode = 'source'"
      >
        {{ t('common.markdownSource') }}
      </button>
      <button
        type="button"
        :class="tabClass(mode === 'rich')"
        :aria-pressed="mode === 'rich'"
        @click="mode = 'rich'"
      >
        {{ t('common.richEditor') }}
      </button>
      <button
        type="button"
        :class="tabClass(mode === 'preview')"
        :aria-pressed="mode === 'preview'"
        @click="mode = 'preview'"
      >
        {{ t('common.preview') }}
      </button>
    </div>
    <textarea
      v-if="!(markdown && locked)"
      v-show="showSource"
      :id="id"
      ref="textarea"
      v-model="value"
      :rows="rows ?? 2"
      :maxlength="maxlength"
      :readonly="readonly"
      :disabled="disabled"
      :placeholder="placeholder"
      :aria-invalid="error ? true : undefined"
      :aria-describedby="describedBy"
      class="max-h-[50dvh] min-h-[96px] w-full resize-none rounded-lg border bg-background px-4 py-3 text-body-lg text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
      :class="
        locked
          ? 'border-secondary'
          : error
            ? 'border-[1.5px] border-destructive shadow-input'
            : 'border-border shadow-input hover:border-muted-foreground'
      "
    />
    <MarkdownText
      v-else
      :text="value ?? ''"
      class="max-h-[50dvh] min-h-[96px] overflow-y-auto rounded-lg border border-secondary bg-background px-4 py-3 text-body-lg text-foreground"
    />
    <div v-if="tabbed" v-show="showRich">
      <MarkdownEditor
        v-model="value"
        :id="`${id}-rich`"
        :label="label"
        :placeholder="placeholder"
        :maxlength="maxlength"
        :described-by="describedBy"
        :invalid="!!error"
      />
    </div>
    <div
      v-if="tabbed"
      v-show="showPreview"
      :id="`${id}-preview`"
      class="max-h-[50dvh] min-h-[96px] overflow-y-auto rounded-lg border border-border bg-background px-4 py-3 text-body-lg text-foreground"
    >
      <MarkdownText v-if="value" :text="value" />
    </div>
    <div
      v-if="footText || maxlength"
      :id="`${id}-foot`"
      class="flex items-start gap-4 text-body"
      :class="error ? 'text-destructive-dark' : 'text-muted-foreground'"
    >
      <p class="min-w-0 flex-1" :role="error ? 'alert' : undefined">{{ footText }}</p>
      <p v-if="maxlength" class="shrink-0 whitespace-nowrap">{{ count }} / {{ maxlength }}</p>
    </div>
  </div>
</template>
