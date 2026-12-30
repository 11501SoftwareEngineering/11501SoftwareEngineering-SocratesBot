<script setup lang="ts">
/**
 * 全班觀點 →「摘要審閱」的修改畫面。對應 Figma「P13-1_Teacher_Result」（node 171:211）：
 *   全班觀點分布：甜甜圈圖、全班摘要；觀點總結；各組的共同理由；尚待追問、不足與限制（都可以直接修改）
 *   觀點群組卡：「檢視報告↗」切到學生報告並套用這個群組的 tag
 *   最下面的卡片：取消（還沒發布過時是「還原」）｜儲存草稿｜發布摘要
 *
 * 還沒發布時直接是這個畫面；發布後先看到唯讀的 SummaryReadOnly，按「編輯」才進來。
 * 流程（docs/API功能規格.md「全班報告與摘要」）：
 *   儲存草稿 ＝ PATCH /summary
 *   發布摘要 → 視窗確認內容 → POST /summary/review（帶畫面上的文字）→ POST /summary/publish
 *   取消 → 視窗確認 → DELETE /summary/draft，整份草稿刪掉，回到已發布的版本
 * 儲存、發布、捨棄前先重新讀取：內容在別的分頁改過就停下來，不會把舊文字寫到新的分組上。
 */
import { computed, ref, watch } from 'vue'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import {
  isPreparing,
  summariesApi,
  type ClassSummary,
  type SummaryStatus,
  type SummaryText,
  type TeacherSummaryResponse,
} from '@/api/summaries'
import AppBanner from '@/components/common/AppBanner.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import LongTextField from '@/components/form/LongTextField.vue'
import { UploadCircleIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { getApiErrorMessage } from '@/lib/utils'
import { cardClass } from '@/lib/ui'
import SummaryContent from './SummaryContent.vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{
  topicId: string
  data: TeacherSummaryResponse
  /** 背景正在重新整理：內容留著但不能改，完成後會被新的草稿取代 */
  locked?: boolean
  /** 發布成功後更新畫面。不用 emit：更新時這個元件可能已經被唯讀畫面換掉，事件會送不出去 */
  afterPublish: () => Promise<void>
  /** 捨棄草稿後更新畫面，理由同上 */
  afterDiscard: () => Promise<void>
}>()
const emit = defineEmits<{ cancel: [] }>()
/** 有還沒儲存的修改；外面用來提醒離開頁面 */
const dirty = defineModel<boolean>('dirty', { default: false })
const queryClient = useQueryClient()

const summary = computed(() => props.data.summary!)
const pad = (v: number) => String(v).padStart(2, '0')
const limit = 8000

/** 這次修改是從哪份內容開始的；跟伺服器上的不同就代表別的地方改過 */
const base = ref<ClassSummary>(summary.value)
const overview = ref('')
const text = ref('')
// 每行一項
const questions = ref('')
const limitations = ref('')
const reasons = ref<string[]>([])

const lines = (value: string) =>
  value
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
/** 老師可以改的全部內容，去掉頭尾空白和空行後拿來比較 */
type Fields = Required<SummaryText>
const joined = (items: string[] = []) => lines(items.join('\n'))
const fieldsOf = (s: ClassSummary): Fields => ({
  overview: s.overview.trim(),
  viewpoint_summary: s.viewpoint_summary.trim(),
  discussion_questions: joined(s.discussion_questions),
  limitations: joined(s.limitations),
  group_reasons: s.groups.map((group) => joined(group.reasons)),
})
const current = computed<Fields>(() => ({
  overview: overview.value.trim(),
  viewpoint_summary: text.value.trim(),
  discussion_questions: lines(questions.value),
  limitations: lines(limitations.value),
  group_reasons: reasons.value.map(lines),
}))
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b)

/** 剛送出的內容：讀回來一樣，就只是自己存好了 */
let sent: Fields | undefined
/** 觀點總結和全班摘要原本一樣時，後端會讓它跟著新的摘要改 */
const savedAs = (incoming: Fields, sentFields: Fields) =>
  same(incoming, sentFields) ||
  same(incoming, { ...sentFields, viewpoint_summary: sentFields.overview })
const conflict = ref(false)

function load(from: ClassSummary = base.value) {
  base.value = from
  overview.value = from.overview
  text.value = from.viewpoint_summary
  questions.value = (from.discussion_questions ?? []).join('\n')
  limitations.value = (from.limitations ?? []).join('\n')
  reasons.value = from.groups.map((group) => (group.reasons ?? []).join('\n'))
  conflict.value = false
  sent = undefined
}
load()

const contentOf = (s: ClassSummary) =>
  JSON.stringify([
    s.version,
    s.overview,
    s.viewpoint_summary,
    s.discussion_questions,
    s.limitations,
    s.groups,
  ])

watch(
  () => !same(current.value, fieldsOf(base.value)),
  (value) => (dirty.value = value),
  { immediate: true, flush: 'sync' },
)

const contentState = () =>
  [contentOf(summary.value), !!props.locked, isPreparing(props.data)] as const
watch(contentState, ([next, , preparing], [previous, wasLocked, wasPreparing]) => {
  // 整理好了就換成新的草稿，就算內容剛好一樣；沒送出或整理失敗時，還沒儲存的文字要留著
  if (wasPreparing && !preparing && props.data.preparation_status === 'ready')
    return load(summary.value)
  if (next === previous || conflict.value) return
  const incoming = summary.value
  if (sent && savedAs(fieldsOf(incoming), sent)) {
    // 自己存的：儲存期間又打的字要留著
    if (current.value.viewpoint_summary === sent.viewpoint_summary)
      text.value = incoming.viewpoint_summary
    base.value = incoming
    sent = undefined
  } else if (wasLocked || !dirty.value) load(incoming)
  else conflict.value = true
})

const tooLong = (value = '') => (value.length > limit ? t('errors.maxChars', { max: limit }) : '')
const invalid = computed(
  () =>
    !overview.value.trim() ||
    !text.value.trim() ||
    [overview.value, text.value, questions.value, limitations.value, ...reasons.value].some(
      (value) => value.length > limit,
    ),
)
/** 沒改過的部分送原本的文字或不送，不要因為頭尾空白被當成修改 */
function payload(): SummaryText {
  const now = current.value
  const before = fieldsOf(base.value)
  const changed = <K extends keyof Fields>(key: K) =>
    same(now[key], before[key]) ? undefined : now[key]
  return {
    overview: changed('overview') ?? base.value.overview,
    viewpoint_summary: changed('viewpoint_summary') ?? base.value.viewpoint_summary,
    discussion_questions: changed('discussion_questions'),
    limitations: changed('limitations'),
    group_reasons: changed('group_reasons'),
  }
}

const error = ref('')
const saved = ref(false)
watch(dirty, (value) => value && (saved.value = false))

const refresh = () =>
  queryClient.invalidateQueries({ queryKey: ['topics', props.topicId, 'summary'] })

class ConflictError extends Error {}
async function assertUnchanged() {
  const current = await summariesApi.get(props.topicId)
  if (
    isPreparing(current) ||
    !current.summary ||
    contentOf(current.summary) !== contentOf(base.value)
  )
    throw new ConflictError()
}
const onError = (fallback: string) => (err: unknown) => {
  if (err instanceof ConflictError) {
    conflict.value = true
    publishOpen.value = false
    discardOpen.value = false
  } else error.value = getApiErrorMessage(err, fallback)
  // 等讀回最新內容才能再按，不然重試會被當成別人改過
  return refresh()
}

const save = useMutation({
  mutationFn: async () => {
    await assertUnchanged()
    sent = current.value
    await summariesApi.edit(props.topicId, payload())
  },
  onMutate: () => (error.value = ''),
  onSuccess: async () => {
    await refresh()
    saved.value = true
  },
  onError: onError(t('errors.saveFailed')),
})

const publishOpen = ref(false)
const publish = useMutation({
  mutationFn: async () => {
    await assertUnchanged()
    sent = current.value
    await summariesApi.review(props.topicId, payload())
    await summariesApi.publish(props.topicId)
  },
  onMutate: () => (error.value = ''),
  onSuccess: async () => {
    await props.afterPublish()
    publishOpen.value = false
  },
  onError: onError(t('perspective.publishFailed')),
})
function askPublish() {
  error.value = ''
  publishOpen.value = true
}

const discardOpen = ref(false)
const discardDraft = useMutation({
  mutationFn: async () => {
    await assertUnchanged()
    await summariesApi.discardDraft(props.topicId)
  },
  onMutate: () => (error.value = ''),
  onSuccess: async () => {
    // 先放掉畫面上的文字，讀回來的內容才不會被當成別人改過
    load()
    await props.afterDiscard()
    discardOpen.value = false
  },
  onError: onError(t('perspective.discardFailed')),
})

const busy = computed(
  () =>
    props.locked || save.isPending.value || publish.isPending.value || discardDraft.isPending.value,
)
const live = computed(() => props.data.published_version)
/** 內容已經發布過（發布中、或撤回後還沒改）：再改就是下一版 */
const everPublished = computed(() => props.data.published_versions.includes(summary.value.version))
const nextVersion = computed(() =>
  everPublished.value && dirty.value ? summary.value.version + 1 : summary.value.version,
)
const canPublish = computed(
  () =>
    !busy.value &&
    !invalid.value &&
    !conflict.value &&
    // 跟學生看到的一樣，沒有東西可以發布
    (dirty.value || summary.value.version !== live.value),
)

const STATUS_TONE: Record<SummaryStatus, 'primary' | 'secondary'> = {
  draft: 'secondary',
  reviewed: 'secondary',
  published: 'primary',
  withdrawn: 'secondary',
}
// 審閱只是發布的前一步，對老師來說還是草稿；編輯已發布的內容也是在寫新的草稿
const status = computed<SummaryStatus>(() =>
  live.value || summary.value.summary_status === 'reviewed'
    ? 'draft'
    : summary.value.summary_status,
)

/** 取消＝捨棄整份草稿，回到已發布的版本；什麼都沒改就直接離開 */
function cancel() {
  error.value = ''
  if (dirty.value || !everPublished.value) discardOpen.value = true
  else emit('cancel')
}
function discard() {
  // 有發布中的版本，而且草稿已經存在後端：要連後端的一起刪掉
  if (live.value && !everPublished.value) return discardDraft.mutate()
  discardOpen.value = false
  load(summary.value)
  if (live.value) emit('cancel')
}
</script>

<template>
  <div class="flex min-w-0 flex-col gap-4 [overflow-wrap:anywhere]">
    <div class="flex flex-wrap items-center gap-4 text-body-lg text-foreground">
      <StatusTag :tone="STATUS_TONE[status]">{{
        t(`perspective.versionStatus.${status}`)
      }}</StatusTag>
      <slot name="version" />
      <span v-if="live" class="text-body text-muted-foreground">
        {{ t('perspective.studentsSee', { v: pad(live) }) }}
      </span>
      <div v-if="$slots.actions" class="ml-auto"><slot name="actions" /></div>
    </div>

    <SummaryContent :summary="summary">
      <template #overview>
        <LongTextField
          v-model="overview"
          markdown
          :disabled="locked"
          :maxlength="limit"
          :label="t('report.summary')"
          :rows="3"
          :error="tooLong(overview)"
        />
      </template>
      <template #viewpoint>
        <LongTextField
          v-model="text"
          markdown
          :disabled="locked"
          :label="t('report.viewpointSummary')"
          :maxlength="limit"
          :error="tooLong(text)"
          :rows="4"
        />
      </template>
      <template #reasons="{ index }">
        <LongTextField
          v-model="reasons[index]"
          :disabled="locked"
          :label="t('report.groupReasons')"
          :hint="t('report.oneItemPerLine')"
          :maxlength="limit"
          :error="tooLong(reasons[index])"
        />
      </template>
      <template #details>
        <section :class="[cardClass, 'space-y-4 p-5']">
          <LongTextField
            v-model="questions"
            :disabled="locked"
            :label="t('report.openQuestions')"
            :hint="t('report.oneItemPerLine')"
            :maxlength="limit"
            :error="tooLong(questions)"
          />
          <LongTextField
            v-model="limitations"
            :disabled="locked"
            :label="t('report.summaryLimitations')"
            :hint="t('report.oneItemPerLine')"
            :maxlength="limit"
            :error="tooLong(limitations)"
          />
        </section>
      </template>
    </SummaryContent>

    <AppBanner v-if="conflict" type="error">
      {{ t('perspective.conflict') }}
      <button
        type="button"
        class="rounded font-bold underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"
        :disabled="busy"
        @click="load(summary)"
      >
        {{ t('perspective.loadLatest') }}
      </button>
    </AppBanner>
    <AppBanner v-else-if="error && !publishOpen && !discardOpen" type="error">{{
      error
    }}</AppBanner>

    <!-- 放不下（例如德文）時按鈕整組換到下一行靠右，不撐出畫面 -->
    <div
      :class="[
        cardClass,
        'flex flex-col gap-3 px-4 py-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between',
      ]"
    >
      <p role="status" class="text-body text-muted-foreground">
        {{ dirty ? t('perspective.unsaved') : saved ? t('perspective.draftSaved') : '' }}
      </p>
      <div class="ml-auto flex flex-wrap justify-end gap-3">
        <Button v-if="live" variant="ghost-muted" :disabled="busy" @click="cancel">{{
          t('common.cancel')
        }}</Button>
        <Button
          v-else
          variant="ghost-muted"
          :disabled="busy || !dirty"
          @click="discardOpen = true"
          >{{ t('perspective.revert') }}</Button
        >
        <Button
          variant="secondary"
          :disabled="busy || invalid || conflict || !dirty"
          @click="save.mutate()"
          >{{ save.isPending.value ? t('common.saving') : t('perspective.saveDraft') }}</Button
        >
        <Button :disabled="!canPublish" @click="askPublish">
          <UploadCircleIcon /> {{ t('perspective.publish') }}
        </Button>
      </div>
    </div>

    <ConfirmDialog
      v-model:open="publishOpen"
      :title="t('perspective.publishTitle')"
      :confirm-text="t('perspective.publish')"
      :loading="publish.isPending.value"
      :error="error"
      @confirm="publish.mutate()"
    >
      <p>{{ t('perspective.publishCheck') }}</p>
      <p class="mt-2">
        {{
          live
            ? t('perspective.publishReplaces', { from: pad(live), v: pad(nextVersion) })
            : t('perspective.publishAs', { v: pad(nextVersion) })
        }}
      </p>
    </ConfirmDialog>
    <ConfirmDialog
      v-model:open="discardOpen"
      :title="live ? t('perspective.discardDraftTitle') : t('perspective.discardTitle')"
      :description="
        live
          ? t('perspective.discardDraftDescription', { v: pad(live) })
          : t('perspective.discardDescription')
      "
      :confirm-text="live ? t('perspective.discardDraft') : t('perspective.discard')"
      :loading="discardDraft.isPending.value"
      :error="error"
      destructive
      @confirm="discard"
    />
  </div>
</template>
