<script setup lang="ts">
import ViewpointTag from '@/components/common/ViewpointTag.vue'
/**
 * 全班觀點 →「學生報告」。對應 Figma「P13-2_Teacher_Result」（node 724:2527）：
 *   搜尋、「清除 tag」；觀點 tag（摘要的群組）可以點來篩選；「目前 tag：… X 份報告」
 *   表格：姓名、匿名代碼、目前觀點、使用回合數、提交時間、學生報告（檢視）
 * 「檢視」打開那位學生的個人報告（Figma「P13_StudentReport」）。
 * API：GET /topics/{topicId}/reports；觀點 tag 是摘要（GET /topics/{topicId}/summary）的 groups，用 report_ids 對應報告
 */
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { summariesApi, summaryKeys } from '@/api/summaries'
import type { ReportGroup, TeachingReport, TopicReports } from '@/api/summaries'
import SearchInput from '@/components/common/SearchInput.vue'
import QueryState from '@/components/common/QueryState.vue'
import { CloseRingIcon, FileIcon } from '@/components/icons'
import PersonalReport from '@/components/report/PersonalReport.vue'
import ReportTranslationNotice from '@/components/report/ReportTranslationNotice.vue'
import { useReportTranslationFallback } from '@/composables/useReportTranslationFallback'
import { groupColor } from '@/components/report/colors'
import { Button } from '@/components/ui/button'
import { Dialog, DialogScrollContent, DialogTitle } from '@/components/ui/dialog'
import { useSearch } from '@/composables/useSearch'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{ data: TopicReports; groups: ReportGroup[] }>()
const group = defineModel<string>('group', { default: '' })

const current = computed(() => props.groups.find((g) => g.group_id === group.value))
const grouped = computed(() => new Set(props.groups.flatMap((g) => g.report_ids)))

const filtered = computed(() =>
  props.data.reports.filter((r) =>
    !group.value
      ? true
      : group.value === 'ungrouped'
        ? !grouped.value.has(r.report_id)
        : (current.value?.report_ids.includes(r.report_id) ?? false),
  ),
)
const { keyword, results } = useSearch(
  () => filtered.value,
  (r) => [r.student_display_name, r.anonymous_id ?? '', r.final_viewpoint ?? ''],
)

// 照 Prototype：切換或清除 tag 時清空搜尋字詞
watch(group, () => (keyword.value = ''))

const selected = ref<TeachingReport | null>(null)
const { showOriginal, translationError } = useReportTranslationFallback(
  () => selected.value?.session_id ?? '',
)
const detail = useQuery({
  queryKey: computed(() => [
    ...summaryKeys.reports(selected.value?.topic_id ?? ''),
    selected.value?.session_id ?? '',
    showOriginal.value ? 'original' : 'translated',
  ]),
  queryFn: () =>
    summariesApi.reports(selected.value!.topic_id, selected.value!.session_id, {
      original: showOriginal.value,
    }),
  enabled: () => !!selected.value,
  retry: false,
})
const selectedReport = computed(() => detail.data.value?.reports[0])
const translationFailed = computed(() => translationError(detail.error.value))
function retryTranslation() {
  const switching = showOriginal.value
  showOriginal.value = false
  if (!switching) void detail.refetch()
}
const open = computed({
  get: () => !!selected.value,
  set: (value: boolean) => {
    if (!value) selected.value = null
  },
})
</script>

<template>
  <div class="flex flex-col gap-3">
    <div class="flex items-center gap-3">
      <SearchInput
        v-model="keyword"
        :label="t('perspective.searchReports')"
        class="min-w-0 flex-1"
      />
      <Button variant="secondary" :disabled="!group" @click="group = ''"
        ><CloseRingIcon /> {{ t('perspective.clearTag') }}</Button
      >
    </div>

    <ul v-if="groups.length" class="flex flex-wrap gap-3" :aria-label="t('perspective.tags')">
      <li v-for="(g, i) in groups" :key="g.group_id" class="min-w-0 max-w-[380px]">
        <ViewpointTag
          :label="g.name"
          :color="groupColor(i)"
          :selected="group === g.group_id"
          @click="group = group === g.group_id ? '' : g.group_id"
        />
      </li>
    </ul>
    <p class="flex flex-wrap gap-x-3 text-body text-muted-foreground" role="status">
      <span
        >{{ t('perspective.currentTag')
        }}<b class="font-bold text-foreground">{{ current?.name ?? t('perspective.all') }}</b></span
      >
      <span>{{ t('perspective.reportCount', { n: results.length }) }}</span>
    </p>

    <!-- 手機：表格 760px 放不下（「檢視」要滑到最右邊），改成一人一張卡片 -->
    <ul class="flex flex-col gap-3 sm:hidden">
      <li
        v-if="!results.length"
        class="rounded-2xl bg-card px-4 py-6 text-center text-body-lg text-muted-foreground shadow-elevated"
      >
        {{ data.reports.length ? t('perspective.noMatch') : t('perspective.noReports') }}
      </li>
      <li
        v-for="r in results"
        :key="r.report_id"
        class="flex flex-col gap-2 rounded-2xl bg-card px-4 py-3 text-foreground shadow-elevated"
      >
        <div class="flex items-center justify-between gap-3">
          <p class="min-w-0 text-body-lg">
            <b class="font-bold">{{ r.student_display_name }}</b>
            <span class="ml-2 text-body text-muted-foreground">{{ r.anonymous_id ?? '—' }}</span>
          </p>
          <Button
            variant="secondary"
            :aria-label="t('perspective.viewAria', { name: r.student_display_name })"
            @click="selected = r"
          >
            <FileIcon /> {{ t('perspective.view') }}
          </Button>
        </div>
        <p class="line-clamp-2 text-body-lg">{{ r.final_viewpoint ?? '—' }}</p>
        <p class="flex flex-wrap gap-x-4 text-body text-muted-foreground">
          <span
            >{{ t('perspective.colTurns') }}
            <b class="font-normal text-foreground">{{ r.completed_turns }}</b></span
          >
          <span
            >{{ t('perspective.colSubmitted') }}
            <b class="font-normal text-foreground">{{
              r.completed_at?.slice(0, 10) ?? '—'
            }}</b></span
          >
        </p>
      </li>
    </ul>

    <div class="hidden overflow-x-auto rounded-2xl shadow-elevated sm:block">
      <!-- Figma「P13-2」表格：表頭輔色加深 20%、白字 20px 粗體；內容 18px 文字主色；滑過的列底色 #EBE9E1 -->
      <table class="w-full min-w-[760px] border-collapse bg-card text-center text-body-lg">
        <thead class="bg-[#AAA195] text-[20px] font-bold leading-none text-white">
          <tr>
            <th scope="col" class="w-[116px] px-2 py-4">{{ t('perspective.colName') }}</th>
            <th scope="col" class="w-[116px] px-2 py-4">{{ t('perspective.colAnonymous') }}</th>
            <th scope="col" class="px-2 py-4">{{ t('perspective.colViewpoint') }}</th>
            <th scope="col" class="w-[116px] px-2 py-4">{{ t('perspective.colTurns') }}</th>
            <th scope="col" class="w-[146px] px-2 py-4">{{ t('perspective.colSubmitted') }}</th>
            <th scope="col" class="w-[146px] px-2 py-4">{{ t('perspective.colReport') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!results.length">
            <td colspan="6" class="px-3 py-6 text-muted-foreground">
              {{ data.reports.length ? t('perspective.noMatch') : t('perspective.noReports') }}
            </td>
          </tr>
          <tr
            v-for="r in results"
            :key="r.report_id"
            class="border-t-2 border-muted-foreground/40 text-foreground transition-colors hover:bg-border"
            :class="selected?.report_id === r.report_id && 'bg-border'"
          >
            <td class="px-2 py-4">{{ r.student_display_name }}</td>
            <td class="px-2 py-4">{{ r.anonymous_id ?? '—' }}</td>
            <td class="max-w-[490px] truncate px-2 py-4 text-left" :title="r.final_viewpoint ?? ''">
              {{ r.final_viewpoint ?? '—' }}
            </td>
            <td class="px-2 py-4">{{ r.completed_turns }}</td>
            <td class="px-2 py-4">{{ r.completed_at?.slice(0, 10) ?? '—' }}</td>
            <td class="px-2 py-3">
              <Button
                variant="secondary"
                :aria-label="t('perspective.viewAria', { name: r.student_display_name })"
                @click="selected = r"
              >
                <FileIcon /> {{ t('perspective.view') }}
              </Button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="data.processing_count || data.failed_count" class="text-body text-muted-foreground">
      {{
        t('perspective.pending', {
          processing: data.processing_count,
          failed: data.failed_count,
        })
      }}
    </p>

    <Dialog v-model:open="open">
      <!-- 上方留給右上角的關閉按鈕（自己一個區塊），姓名和「匯出 PDF」在下面 -->
      <DialogScrollContent class="max-w-[883px] bg-card p-6 pt-20 sm:p-10 sm:pt-20">
        <DialogTitle class="sr-only">{{
          t('perspective.reportTitle', { name: selected?.student_display_name ?? '' })
        }}</DialogTitle>
        <QueryState
          :loading="detail.isPending.value || detail.isFetching.value"
          :error="translationFailed ? null : detail.error.value"
          :empty="!selectedReport && !translationFailed"
          :error-text="t('report.personalError')"
          :empty-text="t('perspective.noReports')"
          @retry="detail.refetch()"
        >
          <ReportTranslationNotice
            :failed="translationFailed"
            :original="showOriginal && !!selectedReport"
            :busy="detail.isFetching.value"
            @retry="retryTranslation"
            @original="showOriginal = true"
          />
          <PersonalReport
            v-if="selectedReport && !translationFailed"
            :report="selectedReport"
            :name="selectedReport.student_display_name"
          />
        </QueryState>
      </DialogScrollContent>
    </Dialog>
  </div>
</template>
