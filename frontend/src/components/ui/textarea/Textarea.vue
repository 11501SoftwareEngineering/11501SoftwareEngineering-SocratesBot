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
        'flex w-full resize-y rounded-lg border border-border bg-background px-4 py-3 text-base text-foreground shadow-input',
        'placeholder:text-muted-foreground/70',
        'transition-[color,background-color,border-color,box-shadow,transform] duration-200 hover:border-foreground focus-visible:border-foreground focus-visible:outline-none',
        // 打字中微微浮起並出現陰影（useTactile 手感；減少動態時只有陰影）
        'focus-visible:shadow-lift motion-safe:focus-visible:-translate-y-0.5',
        'disabled:cursor-not-allowed disabled:opacity-50',
        props.class,
      )
    "
  />
</template>
