<script setup lang="ts">
/**
 * 搜尋框。對應 Figma 元件頁「SearchBar」（node 234:1210）。
 *   Default：白底、#EBE9E1 外框、外陰影、圓角 16px、高 36px（手機 44px：要打字的欄位整個框都要好點，輸入區撐滿框的高度）
 *   Hover / Active（輸入中）：外框變成文字輔色 #787973
 *
 * 用法：
 *   <SearchInput v-model="keyword" label="搜尋老師" />
 *
 * - 按 ⊗ 或 Esc 會清空，焦點留在輸入框；⊗ 按下有縮放回彈手感（v-press）
 * - 輸入中外框微微浮起並出現陰影
 * - label 給螢幕報讀器用（畫面上不顯示），placeholder 不能取代 label
 */
import type { HTMLAttributes } from 'vue'
import { ref } from 'vue'
import { CloseRingIcon, SearchIcon } from '@/components/icons'
import { cn } from '@/lib/utils'
import { vPress } from '@/composables/useTactile'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    label?: string
    placeholder?: string
    disabled?: boolean
    class?: HTMLAttributes['class']
  }>(),
  {},
)

const keyword = defineModel<string>({ default: '' })
const inputRef = ref<HTMLInputElement | null>(null)

function handleClear() {
  keyword.value = ''
  inputRef.value?.focus()
}
</script>

<template>
  <div
    :class="
      cn(
        'flex h-11 w-full items-center sm:h-9 gap-1 rounded-2xl border border-border bg-card p-2 shadow-elevated transition-[color,background-color,border-color,box-shadow,transform] duration-200',
        'hover:border-muted-foreground focus-within:border-muted-foreground focus-within:ring-[3px] focus-within:ring-ring/50',
        'focus-within:shadow-lift motion-safe:focus-within:-translate-y-0.5',
        disabled && 'pointer-events-none opacity-50',
        props.class,
      )
    "
  >
    <SearchIcon class="size-6 shrink-0" />
    <input
      ref="inputRef"
      v-model="keyword"
      type="search"
      :aria-label="label ?? t('common.search')"
      :placeholder="placeholder ?? t('common.search')"
      :disabled="disabled"
      class="min-w-0 flex-1 self-stretch bg-transparent text-body-lg text-foreground outline-none placeholder:text-muted-foreground [&::-webkit-search-cancel-button]:appearance-none"
      @keydown.esc="handleClear"
    />
    <button
      v-press
      type="button"
      :aria-label="t('common.clearSearch')"
      :disabled="disabled || !keyword"
      class="flex size-6 shrink-0 items-center justify-center rounded-full outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 enabled:hover:brightness-75"
      @click="handleClear"
    >
      <CloseRingIcon class="size-6" />
    </button>
  </div>
</template>
