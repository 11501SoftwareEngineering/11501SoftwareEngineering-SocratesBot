<script setup lang="ts">
/**
 * 一份全班摘要的內容：全班觀點分布、觀點總結、觀點群組卡、尚待追問和限制，唯讀（SummaryReadOnly）和修改（SummaryReviewTab）共用。
 * 預設用 Markdown 顯示文字；修改時用 #overview、#viewpoint、#reasons、#details 插槽換成輸入框。
 * 組內差異只有老師看得到（學生頁不顯示）。
 */
import { computed } from 'vue'
import { groupCode, type ClassSummary } from '@/api/summaries'
import MarkdownText from '@/components/common/MarkdownText.vue'
import GroupCard from '@/components/report/GroupCard.vue'
import SummaryDetails from '@/components/report/SummaryDetails.vue'
import SummaryOverview from '@/components/report/SummaryOverview.vue'
import { cardClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const props = defineProps<{ summary: ClassSummary }>()

const meta = computed(() =>
  t('report.summaryStats', {
    grouped: props.summary.groups.reduce((n, g) => n + g.count, 0),
    total: props.summary.denominator,
    groups: props.summary.groups.length,
    ungrouped: props.summary.ungrouped_report_ids.length,
  }),
)
</script>

<template>
  <!-- 這一版是跟 AI 討論後重新分類的（#307） -->
  <p v-if="summary.teacher_guidance" class="text-body text-muted-foreground">
    {{ t('perspective.discussion.madeFrom') }}{{ summary.teacher_guidance }}
  </p>

  <SummaryOverview
    :counts="summary.groups.map((g) => g.count)"
    :total="summary.denominator"
    :meta="meta"
  >
    <template #text>
      <slot name="overview">
        <h3 class="text-[20px] font-medium leading-none text-foreground">
          {{ t('report.summary') }}
        </h3>
        <MarkdownText :text="summary.overview" class="text-body-lg text-foreground" />
      </slot>
    </template>
  </SummaryOverview>

  <!-- 舊的摘要沒有分開的觀點總結，後端會回傳跟全班摘要一樣的文字：唯讀時不重複顯示 -->
  <section
    v-if="$slots.viewpoint || summary.viewpoint_summary !== summary.overview"
    :class="[cardClass, 'flex flex-col gap-2 p-5']"
  >
    <slot name="viewpoint">
      <h3 class="text-[20px] font-medium leading-none text-foreground">
        {{ t('report.viewpointSummary') }}
      </h3>
      <MarkdownText :text="summary.viewpoint_summary" class="text-body-lg text-foreground" />
    </slot>
  </section>

  <div v-if="summary.groups.length" class="grid grid-cols-1 gap-4 md:grid-cols-2">
    <GroupCard
      v-for="(group, i) in summary.groups"
      :key="groupCode(i)"
      :index="i"
      :name="group.name"
      :conditions="group.conditions"
      :reasons="$slots.reasons ? undefined : group.reasons"
      :differences="group.internal_differences"
      :count="group.count"
      :total="summary.denominator"
      :percentage="group.percentage"
      :to="{ query: { ...$route?.query, tab: 'reports', group: groupCode(i) } }"
    >
      <slot name="reasons" :index="i" />
    </GroupCard>
  </div>

  <slot name="details"><SummaryDetails :summary="summary" /></slot>
</template>
