<script setup lang="ts">
/**
 * 全班觀點分布卡片。對應 Figma P13-1、P08_Student_Result_03 最上面的卡片：
 *   左：甜甜圈圖（中間總人數）
 *   右：「全班觀點分布」＋觀點總結文字（老師的摘要審閱可以直接改，用 #text 插槽放輸入框）
 *   下：可用報告 XX/XX ｜ 觀點群組 XX（未分類 XX）
 * 有給 names 時可以篩選觀點群組：點圓環的一段或觀點標籤，selected 是選到第幾組（null 是全部）。
 * 選了群組就先把全班的文字藏起來（v-show，輸入到一半的字會留著）。
 */
import DonutChart from './DonutChart.vue'
import MarkdownText from '@/components/common/MarkdownText.vue'
import ViewpointTag from '@/components/common/ViewpointTag.vue'
import { groupColor } from './colors'
import { cardClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

defineProps<{
  counts: number[]
  total: number
  text?: string
  meta: string
  names?: string[]
}>()
const selected = defineModel<number | null>('selected', { default: null })
</script>

<template>
  <section
    :class="[cardClass, 'flex flex-col items-center gap-6 p-6 sm:flex-row sm:items-start']"
    aria-labelledby="class-distribution"
  >
    <DonutChart
      v-model:selected="selected"
      :selectable="!!names"
      :counts="counts"
      :total="total"
      :label="t('report.distributionAria', { n: total })"
    />
    <div class="flex min-w-0 flex-1 flex-col gap-2">
      <h2 id="class-distribution" class="font-heading text-h2-title text-foreground">
        {{ t('report.distribution') }}
      </h2>
      <ul v-if="names?.length" class="flex flex-wrap gap-3" :aria-label="t('perspective.tags')">
        <li v-for="(name, i) in names" :key="i" class="min-w-0 max-w-full sm:max-w-[380px]">
          <ViewpointTag
            :label="name"
            :color="groupColor(i)"
            :selected="selected === i"
            @click="selected = selected === i ? null : i"
          />
        </li>
      </ul>
      <div v-show="selected === null" class="flex flex-col gap-2">
        <slot name="text">
          <MarkdownText :text="text ?? ''" class="text-body-lg text-muted-foreground" />
        </slot>
      </div>
      <p class="text-body text-muted-foreground">{{ meta }}</p>
    </div>
  </section>
</template>
