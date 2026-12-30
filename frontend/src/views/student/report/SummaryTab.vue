<script setup lang="ts">
/**
 * 探索結果報告 →「全班摘要」分頁。對應 Figma「P08_Student_Result_03」（node 787:2744）。
 * API：GET /topics/{topicId}/summary/published（老師發布後才有；沒有姓名、匿名代碼、原話）
 */
import { computed } from 'vue'
import { cardClass } from '@/lib/ui'
import { useQuery } from '@tanstack/vue-query'
import { summariesApi, summaryKeys } from '@/api/summaries'
import ComingSoon from '@/components/common/ComingSoon.vue'
import QueryState from '@/components/common/QueryState.vue'
import GroupCard from '@/components/report/GroupCard.vue'
import SummaryDetails from '@/components/report/SummaryDetails.vue'
import MarkdownText from '@/components/common/MarkdownText.vue'
import SummaryOverview from '@/components/report/SummaryOverview.vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{ topicId: string }>()

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => summaryKeys.published(props.topicId)),
  queryFn: () => summariesApi.published(props.topicId),
  enabled: () => !!props.topicId,
})

const meta = computed(() => {
  const s = data.value
  if (!s) return ''
  const grouped = s.denominator - s.ungrouped_count
  return t('report.summaryStats', {
    grouped,
    total: s.denominator,
    groups: s.groups.length,
    ungrouped: s.ungrouped_count,
  })
})
</script>

<template>
  <QueryState
    class="min-w-0 [overflow-wrap:anywhere]"
    :loading="isPending"
    :error="error"
    :error-text="t('report.summaryError')"
    @retry="refetch()"
  >
    <ComingSoon v-if="!data" :title="t('report.noSummaryTitle')">
      {{ t('report.noSummaryDescription') }}
    </ComingSoon>
    <div v-else class="flex flex-col gap-4">
      <SummaryOverview
        :counts="data.groups.map((g) => g.count)"
        :total="data.denominator"
        :text="data.overview"
        :meta="meta"
      />
      <section
        v-if="data.viewpoint_summary && data.viewpoint_summary !== data.overview"
        :class="[cardClass, 'space-y-2 p-5']"
      >
        <h2 class="font-heading text-h2-title text-foreground">
          {{ t('report.viewpointSummary') }}
        </h2>
        <MarkdownText :text="data.viewpoint_summary" class="text-body-lg text-foreground" />
      </section>
      <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
        <GroupCard
          v-for="(group, i) in data.groups"
          :key="group.name"
          :index="i"
          :name="group.name"
          :conditions="group.conditions"
          :reasons="group.reasons"
          :count="group.count"
          :total="data.denominator"
          :percentage="group.percentage"
        />
      </div>
      <SummaryDetails :summary="data" />
    </div>
  </QueryState>
</template>
