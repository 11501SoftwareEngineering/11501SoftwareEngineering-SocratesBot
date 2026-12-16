<script setup lang="ts">
/**
 * 公告卡片。對應 Figma 元件頁「Card_News」（node 70:203）。
 *   標題（H4 20px）＋右上角日期（Caption 14px）＋內文（Body2 16px）
 *   收合時內文只顯示一行，點卡片展開全文，再點一次收合
 *   hover 微微浮起＋陰影，按下時稍微縮小
 *
 * 用法：
 *   <NewsCard v-for="a in announcements" :key="a.id"
 *     :title="a.title" :date="a.published_at" :content="a.content" />
 */
import type { HTMLAttributes } from 'vue'
import { computed, useId } from 'vue'
import { cn } from '@/lib/utils'

const props = defineProps<{
  title: string
  content: string
  /** ISO 日期字串，會用台北時區顯示成 YYYY-MM-DD */
  date?: string
  class?: HTMLAttributes['class']
}>()

const expanded = defineModel<boolean>('expanded', { default: false })
const contentId = useId()

const displayDate = computed(() => {
  if (!props.date) return ''
  const d = new Date(props.date)
  if (Number.isNaN(d.getTime())) return props.date
  return d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Taipei' })
})
</script>

<template>
  <article
    :class="
      cn(
        'relative rounded-2xl border border-border bg-card p-4 text-card-foreground shadow-elevated transition-[color,background-color,border-color,box-shadow,transform] duration-200',
        'hover:border-[1.5px] hover:border-muted-foreground hover:bg-background focus-within:ring-[3px] focus-within:ring-ring/50',
        'motion-safe:hover:-translate-y-0.5 hover:shadow-lift has-[[data-card-target]:active]:scale-[0.99]',
        props.class,
      )
    "
  >
    <!-- 手機：日期放到標題下面，標題才不會被日期擠到只剩一兩個字換行 -->
    <div
      class="flex flex-col gap-1 p-[5px] pb-2 sm:flex-row sm:items-start sm:justify-between sm:gap-4"
    >
      <h3 class="min-w-0">
        <button
          type="button"
          data-card-target
          class="text-left text-h2-title text-foreground outline-none after:absolute after:inset-0 after:rounded-2xl"
          :aria-expanded="expanded"
          :aria-controls="contentId"
          @click="expanded = !expanded"
        >
          {{ title }}
        </button>
      </h3>
      <time
        v-if="displayDate"
        :datetime="date"
        class="shrink-0 text-caption text-muted-foreground sm:pt-0.5"
      >
        {{ displayDate }}
      </time>
    </div>
    <p
      :id="contentId"
      class="px-[5px] text-body whitespace-pre-line text-muted-foreground"
      :class="!expanded && 'line-clamp-1'"
    >
      {{ content }}
    </p>
  </article>
</template>
