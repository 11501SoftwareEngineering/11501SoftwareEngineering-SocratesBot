<script setup lang="ts">
import type { HTMLAttributes } from 'vue'
import { cn } from '@/lib/utils'

/**
 * 多行輸入框。外觀跟 Input 一樣（Figma「input」元件），用在「課程描述」「輸入問題」。
 */
const props = defineProps<{
  /** 搭配 FormField 時由 v-bind="field" 傳進來，讓 <label for> 對得到這個欄位 */
  id?: string
  class?: HTMLAttributes['class']
  placeholder?: string
  disabled?: boolean
  rows?: number
}>()

const modelValue = defineModel<string>()
</script>

<template>
  <textarea
    :id="id"
    v-model="modelValue"
    data-slot="textarea"
    :rows="rows ?? 5"
    :placeholder="placeholder"
    :disabled="disabled"
    :class="
      cn(
        'flex w-full resize-y rounded-lg border border-border bg-background px-4 py-3 text-body text-foreground shadow-input',
        'placeholder:text-muted-foreground/70',
        // 跟 Input 一樣：滑過邊框轉文字輔色，聚焦轉文字主色＋3px 主色光環，不浮起來
        'transition-[color,background-color,border-color,box-shadow] duration-200 hover:border-muted-foreground focus-visible:border-foreground focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50',
        'disabled:cursor-not-allowed disabled:opacity-50',
        props.class,
      )
    "
  />
</template>
