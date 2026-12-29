<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
import LongTextField from '@/components/form/LongTextField.vue'
/**
 * 全班觀點 →「摘要審閱」。對應 Figma「P13-1_Teacher_Result」（node 171:211）：
 *   版本列：草稿／已審閱／已發布 · Ver. 02 · 日期
 *   全班觀點分布：甜甜圈圖、觀點總結（可以直接修改）
 *   觀點群組卡：「檢視報告↗」切到學生報告並套用這個群組的 tag
 *   最下面：☑ 我已確認統計範圍、群組觀點、公開表述與觀點總結。｜撤回發布｜發布摘要
 *
 * 流程（docs/API功能規格.md v0.2「全班報告與摘要」）：
 *   改文字 → 勾「我已確認…」＝ POST /summary/review（帶畫面上的文字，有改就存成新版本）
 *   → 發布摘要 ＝ POST /summary/publish（只發布最新而且已審閱的版本）
 *   勾選後又改文字，勾選會取消，要重新確認。助教（edit_summary）可以改文字、按「儲存修改」（PATCH），不能審閱或發布。
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import {
  isPreparing,
  groupCode,
  summariesApi,
  summaryKeys,
  type SummaryStatus,
  type TeacherSummaryResponse,
} from '@/api/summaries'
import AppCheckbox from '@/components/common/AppCheckbox.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { CloseRingIcon, TimeIcon, UploadCircleIcon } from '@/components/icons'
import GroupCard from '@/components/report/GroupCard.vue'
import SummaryDetails from '@/components/report/SummaryDetails.vue'
import MarkdownText from '@/components/common/MarkdownText.vue'
import SummaryOverview from '@/components/report/SummaryOverview.vue'
import { Button } from '@/components/ui/button'
import { getApiErrorMessage } from '@/lib/utils'
import { cardClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{
  topicId: string
  data: TeacherSummaryResponse
  canEdit: boolean
  isTeacher: boolean
  /** 背景正在重新整理：內容留著但不能改，完成後會被新的草稿取代 */
  locked?: boolean
}>()
const queryClient = useQueryClient()

const summary = computed(() => props.data.summary!)
const text = ref('')
const overview = ref('')
const questions = ref('')
const limitations = ref('')
const reasons = ref<string[]>([])
const limit = 8000
const lines = (value: string) =>
  value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
/** One item per line; undefined when unchanged, so the server keeps the stored items. */
function edited(value: string, items: string[] = []) {
  const next = lines(value)
  return next.join('\n') === lines(items.join('\n')).join('\n') ? undefined : next
}

function revert() {
  overview.value = summary.value.overview
  text.value = summary.value.viewpoint_summary
  questions.value = (summary.value.discussion_questions ?? []).join('\n')
  limitations.value = (summary.value.limitations ?? []).join('\n')
  reasons.value = summary.value.groups.map((group) => (group.reasons ?? []).join('\n'))
}
watch(
  [
    () => summary.value.summary_id,
    () => summary.value.overview,
    () => summary.value.viewpoint_summary,
  ],
  revert,
  { immediate: true },
)
// 草稿是原地取代，新草稿的文字可能剛好一樣，只有分組不同：整理好了就換掉畫面上的文字
watch(
  () => isPreparing(props.data),
  (preparing) => {
    if (!preparing && props.data.preparation_status === 'ready') revert()
  },
)
const edits = computed(() => ({
  discussion_questions: edited(questions.value, summary.value.discussion_questions),
  limitations: edited(limitations.value, summary.value.limitations),
  group_reasons: summary.value.groups.some((g, i) => edited(reasons.value[i] ?? '', g.reasons))
    ? reasons.value.map(lines)
    : undefined,
}))
const dirty = computed(
  () =>
    Object.values(edits.value).some(Boolean) ||
    overview.value.trim() !== summary.value.overview ||
    text.value.trim() !== summary.value.viewpoint_summary,
)
const invalid = computed(
  () =>
    [overview.value, text.value].some((value) => !value.trim() || value.length > limit) ||
    [questions.value, limitations.value, ...reasons.value].some((value) => value.length > limit),
)
const STATUS_TONE: Record<SummaryStatus, 'primary' | 'secondary'> = {
  draft: 'secondary',
  reviewed: 'primary',
  published: 'primary',
  withdrawn: 'secondary',
}

const error = ref('')
function refresh() {
  void queryClient.invalidateQueries({ queryKey: ['topics', props.topicId, 'summary'] })
  void queryClient.invalidateQueries({ queryKey: summaryKeys.reports(props.topicId) })
}
const payload = () => ({
  overview: overview.value.trim(),
  viewpoint_summary: text.value.trim(),
  ...edits.value,
})
const onError = (fallback: string) => (err: unknown) =>
  (error.value = getApiErrorMessage(err, fallback))

const save = useMutation({
  mutationFn: () => summariesApi.edit(props.topicId, payload()),
  onSuccess: () => ((error.value = ''), refresh()),
  onError: onError(t('errors.saveFailed')),
})
const review = useMutation({
  mutationFn: () => summariesApi.review(props.topicId, payload()),
  onSuccess: () => ((error.value = ''), refresh()),
  onError: onError(t('perspective.reviewFailed')),
})
const publish = useMutation({
  mutationFn: () => summariesApi.publish(props.topicId),
  onSuccess: () => ((error.value = ''), refresh()),
  onError: onError(t('perspective.publishFailed')),
})
const withdraw = useMutation({
  mutationFn: () => summariesApi.withdraw(props.topicId),
  onSuccess: () => ((error.value = ''), refresh()),
  onError: onError(t('perspective.withdrawFailed')),
})

const busy = computed(
  () =>
    props.locked ||
    save.isPending.value ||
    review.isPending.value ||
    publish.isPending.value ||
    withdraw.isPending.value,
)
const reviewed = computed(
  () => !dirty.value && ['reviewed', 'published'].includes(summary.value.summary_status),
)
function toggleReviewed(value: boolean) {
  if (invalid.value) return
  if (value) review.mutate()
  else if (summary.value.summary_status === 'reviewed') save.mutate()
}
const canPublish = computed(
  () =>
    props.isTeacher &&
    !invalid.value &&
    !dirty.value &&
    summary.value.summary_status === 'reviewed',
)

const grouped = computed(() => summary.value.groups.reduce((n, g) => n + g.count, 0))
const meta = computed(() =>
  t('report.summaryStats', {
    grouped: grouped.value,
    total: summary.value.denominator,
    groups: summary.value.groups.length,
    ungrouped: summary.value.ungrouped_report_ids.length,
  }),
)
const date = computed(() =>
  (summary.value.updated_at ?? summary.value.created_at ?? '').slice(0, 10),
)
</script>

<template>
  <div class="flex min-w-0 flex-col gap-4 [overflow-wrap:anywhere]">
    <div class="flex flex-wrap items-center gap-4 text-body-lg text-foreground">
      <StatusTag :tone="STATUS_TONE[summary.summary_status]">{{
        t(`perspective.versionStatus.${summary.summary_status}`)
      }}</StatusTag>
      <span>Ver. {{ String(summary.version).padStart(2, '0') }}</span>
      <span v-if="date" class="flex items-center gap-1"><TimeIcon />{{ date }}</span>
      <span
        v-if="data.published_version && data.published_version !== summary.version"
        class="text-body text-muted-foreground"
      >
        {{ t('perspective.studentsSee', { v: String(data.published_version).padStart(2, '0') }) }}
      </span>
    </div>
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
        <LongTextField
          v-if="canEdit"
          v-model="overview"
          markdown
          :disabled="locked"
          :maxlength="limit"
          :label="t('report.summary')"
          :rows="3"
          :error="overview.length > limit ? t('errors.maxChars', { max: limit }) : ''"
        />
        <MarkdownText v-else :text="summary.overview" class="text-body text-foreground" />
        <div v-if="canEdit && dirty" class="flex items-center gap-3">
          <Button variant="secondary" :disabled="busy || invalid" @click="save.mutate()">{{
            t('perspective.saveChanges')
          }}</Button>
          <Button variant="ghost-muted" :disabled="busy" @click="revert">{{
            t('perspective.revert')
          }}</Button>
        </div>
      </template>
    </SummaryOverview>
    <section
      v-if="canEdit || summary.viewpoint_summary !== summary.overview"
      :class="[cardClass, 'p-5']"
    >
      <h2 v-if="!canEdit" class="font-heading text-h2-title">{{ t('report.viewpointSummary') }}</h2>
      <MarkdownText
        v-if="!canEdit"
        :text="summary.viewpoint_summary"
        class="text-body-lg text-muted-foreground"
      />
      <LongTextField
        v-if="canEdit"
        v-model="text"
        markdown
        :disabled="locked"
        :label="t('report.viewpointSummary')"
        :maxlength="limit"
        :error="text.length > limit ? t('errors.maxChars', { max: limit }) : ''"
        :rows="4"
      />
    </section>

    <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
      <GroupCard
        v-for="(group, i) in summary.groups"
        :key="groupCode(i)"
        :index="i"
        :name="group.name"
        :conditions="group.conditions"
        :differences="group.internal_differences"
        :reasons="canEdit ? undefined : group.reasons"
        :count="group.count"
        :total="summary.denominator"
        :percentage="group.percentage"
        :to="{ query: { tab: 'reports', group: groupCode(i) } }"
      >
        <LongTextField
          v-if="canEdit"
          v-model="reasons[i]"
          :disabled="locked"
          :label="t('report.groupReasons')"
          :hint="t('report.oneItemPerLine')"
          :maxlength="limit"
        />
      </GroupCard>
    </div>
    <section v-if="canEdit" :class="[cardClass, 'space-y-4 p-5']">
      <LongTextField
        v-model="questions"
        :disabled="locked"
        :label="t('report.openQuestions')"
        :hint="t('report.oneItemPerLine')"
        :maxlength="limit"
      />
      <LongTextField
        v-model="limitations"
        :disabled="locked"
        :label="t('report.summaryLimitations')"
        :hint="t('report.oneItemPerLine')"
        :maxlength="limit"
      />
    </section>
    <SummaryDetails v-else :summary="summary" />

    <div
      v-if="isTeacher"
      :class="[
        cardClass,
        'flex flex-col gap-3 px-4 py-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between',
      ]"
    >
      <AppCheckbox
        :model-value="reviewed"
        :disabled="busy || invalid"
        :label="t('perspective.confirmReviewed')"
        @update:model-value="toggleReviewed"
      />
      <!-- 放不下（例如德文）時按鈕整組換到下一行靠右，不撐出畫面 -->
      <div class="ml-auto flex flex-wrap justify-end gap-3">
        <Button
          variant="secondary"
          :disabled="busy || !data.published_version"
          @click="withdraw.mutate()"
        >
          <CloseRingIcon /> {{ t('perspective.withdraw') }}
        </Button>
        <Button :disabled="busy || !canPublish" @click="publish.mutate()">
          <UploadCircleIcon /> {{ t('perspective.publish') }}</Button
        >
      </div>
    </div>
    <AppBanner v-if="error" type="error">{{ error }}</AppBanner>
  </div>
</template>
