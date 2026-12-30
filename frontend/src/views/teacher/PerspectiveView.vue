<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
/**
 * 老師：全班觀點（助教目前不開放，見 showTaNotice）。對應 Figma「P13-1_Teacher_Result」（摘要審閱）、「P13-2_Teacher_Result」（學生報告）、
 * 「P13_StudentReport」（學生報告細節）。
 *   上方：活動標題＋核心問題、第一次整理的按鈕、完成人數／可用報告／觀點群組
 *   分頁：摘要審閱｜學生報告（網址 ?tab=reports&group=群組，可以直接分享篩選結果）
 *   版本選單：看以前發布過的版本，唯讀；學生報告的群組也用選到的那一版
 * API：GET /topics/{topicId}/setup（題目）、GET /topics/{topicId}/reports、GET/POST /topics/{topicId}/summary、
 *      GET /topics/{topicId}/conversation-status、POST /topics/{topicId}/end-conversation（後端 #272）
 * 第一次：「結束對話並整理摘要」→ 先查還有幾個對話開著、跟老師確認 → 結束對話。
 *   還開著的對話會被結束（學生照樣有報告），後端先等個人報告好了再自動整理全班摘要。
 * 摘要都是背景整理：preparation_status 是 pending／processing 時每 3 秒查一次；failed 時可以重試。
 * 進來先看學生看到的版本（SummaryReadOnly），按「編輯」才打開草稿（SummaryReviewTab）和 AI 討論；
 *   還沒有草稿就從已發布的內容開始改。沒有發布中的版本時直接是編輯畫面。
 * 重新整理中內容留在畫面上但不能改，完成時顯示通知。
 * 課程建立者沒有 API 金鑰時仍可以結束對話，但報告和摘要會產生失敗：結束前先警告，失敗後提示設定金鑰再重試。
 * 摘要相關的 API 後端只允許老師，所以整理摘要的按鈕只給老師。
 * 編輯時的「與 AI 討論分類」（#307）也只給老師，可以收起（大螢幕在右邊，小螢幕從下方滑出）：討論完按「依此重新分類」＝ 帶 guidance 重新整理摘要。
 */
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue'
import { createReusableTemplate, useResizeObserver } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { aiApi, aiKeys } from '@/api/ai'
import { courseKeys } from '@/api/courses'
import {
  isPreparing,
  reportGroups,
  summariesApi,
  summaryKeys,
  type TeacherSummaryResponse,
} from '@/api/summaries'
import { topicKeys, topicsApi } from '@/api/topics'
import ComingSoon from '@/components/common/ComingSoon.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import ActivityModel from '@/components/teacher/ActivityModel.vue'
import PageTitle from '@/components/common/PageTitle.vue'
import QueryState from '@/components/common/QueryState.vue'
import TabNav from '@/components/common/TabNav.vue'
import {
  ChatIcon,
  CloseRingIcon,
  DoughnutIcon,
  EditIcon,
  FileIcon,
  GroupIcon,
  RefreshIcon,
  SpinnerIcon,
} from '@/components/icons'
import StatTile from '@/components/report/StatTile.vue'
import { Button } from '@/components/ui/button'
import { useCourse, useCourseTopics } from '@/composables/useCourse'
import { useUnsavedGuard } from '@/composables/useUnsavedGuard'
import { getApiErrorMessage } from '@/lib/utils'
import { pageClass } from '@/lib/ui'
import StudentReportsTab from './perspective/StudentReportsTab.vue'
import SummaryDiscussionPanel from './perspective/SummaryDiscussionPanel.vue'
import SummaryReadOnly from './perspective/SummaryReadOnly.vue'
import SummaryReviewTab from './perspective/SummaryReviewTab.vue'
import SummaryVersionSelect from './perspective/SummaryVersionSelect.vue'
import { DRAFT } from './perspective/version'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

type Tab = 'summary' | 'reports'

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const courseId = computed(() => String(route.params.courseId ?? ''))
const topicId = computed(() => String(route.params.topicId ?? ''))

const { data: course } = useCourseTopics(courseId)
const topic = computed(() => course.value?.topics.find((t) => t.topic_id === topicId.value))
const { data: courseDetail, refetch: refetchCourse } = useCourse(courseId)
const keyMissing = computed(() => courseDetail.value?.ai_key_configured === false)
const isTeacher = computed(() => course.value?.my_role === 'teacher')
// 自己已經有金鑰卻還是缺，代表這門課是別的老師建立的，設定自己的沒有用
const aiSettings = useQuery({
  queryKey: aiKeys.settings,
  queryFn: aiApi.settings,
  enabled: () => isTeacher.value && keyMissing.value,
  retry: false,
})
const canSetKey = computed(() => aiSettings.data.value?.configured === false)
const can = (p: 'view_reports' | 'edit_summary' | 'edit_topics') =>
  isTeacher.value || (course.value?.my_permissions ?? []).includes(p)

const setup = useQuery({
  queryKey: computed(() => topicKeys.setup(topicId.value)),
  queryFn: () => topicsApi.getSetup(topicId.value),
  enabled: () => isTeacher.value || (course.value?.my_permissions ?? []).includes('edit_topics'),
  retry: false,
})
// 活動標題當大標；核心問題常常很長，用內文字級放在標題下面。
// 助教沒有 edit_topics 時拿不到 setup，只顯示標題。
const activityTitle = computed(() => topic.value?.title ?? setup.data.value?.setup.topic ?? '…')
const coreQuestion = computed(() => setup.data.value?.setup.core_question ?? '')

// 核心問題預設只顯示兩行；真的被截掉時才出現「展開題目」
const questionEl = ref<HTMLElement | null>(null)
const questionExpanded = ref(false)
const questionOverflows = ref(false)
function measureQuestion() {
  const el = questionEl.value
  if (el && !questionExpanded.value) questionOverflows.value = el.scrollHeight > el.clientHeight + 1
}
useResizeObserver(questionEl, measureQuestion)
watch(coreQuestion, () => void nextTick(measureQuestion))

const summary = useQuery({
  queryKey: computed(() => summaryKeys.summary(topicId.value)),
  queryFn: () => summariesApi.get(topicId.value),
  enabled: () => !!course.value && isTeacher.value,
  // 背景整理中：每 3 秒查一次進度
  refetchInterval: (query) => (isPreparing(query.state.data) ? 3000 : false),
})
const reports = useQuery({
  queryKey: computed(() => summaryKeys.reports(topicId.value)),
  queryFn: () => summariesApi.reports(topicId.value),
  enabled: () => !!course.value && isTeacher.value,
  // 結束對話後報告一份份產生：還有產生中的、或摘要還在整理時，每 3 秒更新
  refetchInterval: (query) =>
    (query.state.data?.processing_count ?? 0) > 0 || isPreparing(summary.data.value) ? 3000 : false,
})
const preparing = computed(() => isPreparing(summary.data.value))
const prepareFailed = computed(() => summary.data.value?.preparation_status === 'failed')

const latest = computed(() => summary.data.value?.summary ?? null)
/** 整理的進度和結果：還沒有摘要時靠近右上的按鈕，有摘要後在分頁下面、內容的正上方 */
const [DefineNotices, SummaryNotices] = createReusableTemplate()
const liveVersion = computed(() => summary.data.value?.published_version ?? null)

// 發布後先唯讀，按「編輯」才能改；只存在畫面上，重新載入就回到唯讀
const editing = ref(false)
const dirty = ref(false)
const guard = useUnsavedGuard(dirty)
/** 顯示可以修改的草稿；沒有發布中的版本時一定是 */
const showEditor = computed(() => !!latest.value && (!liveVersion.value || editing.value))
/** 從版本選單選的版本；null 是目前的內容（發布中的版本，或正在改的草稿） */
const selected = ref<number | null>(null)
watch(topicId, () => {
  editing.value = false
  selected.value = null
  // 下一個活動可能只有唯讀畫面，不會有編輯畫面來更新它
  dirty.value = false
})
const editorEl = ref<HTMLElement | null>(null)
async function startEdit() {
  editing.value = true
  selected.value = null
  await router.replace({ query: { ...route.query, tab: undefined, group: undefined } })
  // 按下的按鈕消失了，焦點移到修改區
  await nextTick()
  editorEl.value?.focus()
}
async function stopEdit() {
  editing.value = false
  dirty.value = false
  await nextTick()
  document.getElementById('summary-edit')?.focus()
}
async function afterPublish() {
  await queryClient.invalidateQueries({ queryKey: ['topics', topicId.value, 'summary'] })
  // 整理好的那份草稿已經發布或捨棄了
  refreshDone.value = false
  await stopEdit()
}
/** 捨棄草稿後，跟 AI 的討論說的是已經不在的內容，換一個新的面板 */
const discussionKey = ref(0)
async function afterDiscard() {
  await afterPublish()
  discussionKey.value++
}

const publishedVersions = computed(() => summary.data.value?.published_versions ?? [])
/** 最新的內容還沒發布過 */
const hasDraft = computed(
  () => !!latest.value && !publishedVersions.value.includes(latest.value.version),
)
/** 沒有從選單選版本時，畫面上是哪一版；編輯已發布的內容也算草稿 */
const currentVersion = computed(() => {
  if (!showEditor.value) return liveVersion.value ?? DRAFT
  return hasDraft.value || liveVersion.value ? DRAFT : (latest.value?.version ?? DRAFT)
})
const selectedVersion = computed({
  get: () => selected.value ?? currentVersion.value,
  set: (version: number) => {
    if (version === DRAFT) return void startEdit()
    selected.value = version === currentVersion.value ? null : version
    // 群組代號只在同一版裡有意義，換版本就清掉
    if (route.query.group) group.value = ''
  },
})
const versionProps = computed(() => ({
  versions: publishedVersions.value,
  live: liveVersion.value,
  hasDraft: hasDraft.value || (!!liveVersion.value && showEditor.value),
}))

/** 正在唯讀顯示的版本：學生看到的版本，或從選單選的舊版；null 是在編輯 */
const readVersion = computed(() => selected.value ?? (showEditor.value ? null : liveVersion.value))
// 不是最新的內容時要另外讀取
const read = useQuery({
  queryKey: computed(() => summaryKeys.summary(topicId.value, readVersion.value ?? undefined)),
  queryFn: () => summariesApi.get(topicId.value, readVersion.value!),
  enabled: () =>
    !!readVersion.value && !!latest.value && readVersion.value !== latest.value.version,
})
const readSummary = computed(() =>
  readVersion.value === latest.value?.version ? latest.value : (read.data.value?.summary ?? null),
)

/** 畫面上顯示的那一份；群組代號依順序產生，學生報告的篩選要用同一份 */
const shown = computed(() => (readVersion.value ? readSummary.value : latest.value))
const groups = computed(() => reportGroups(shown.value))

const withdrawOpen = ref(false)
const withdraw = useMutation({
  mutationFn: () => summariesApi.withdraw(topicId.value),
  onSuccess: async () => {
    await queryClient.invalidateQueries({ queryKey: ['topics', topicId.value, 'summary'] })
    withdrawOpen.value = false
    selected.value = null
  },
})
function askWithdraw() {
  withdraw.reset()
  withdrawOpen.value = true
}

const tab = computed<Tab>({
  get: () => (route.query.tab === 'reports' ? 'reports' : 'summary'),
  set: (value) =>
    void router.replace({
      query: { ...route.query, tab: value === 'summary' ? undefined : value },
    }),
})
const group = computed({
  get: () => String(route.query.group ?? ''),
  set: (value: string) =>
    void router.replace({ query: { ...route.query, group: value || undefined } }),
})
const tabs = computed(() => [
  { key: 'summary' as const, label: t('perspective.reviewTab') },
  ...(isTeacher.value
    ? [
        {
          key: 'reports' as const,
          label: t('perspective.reportsTab'),
          count: reports.data.value?.reports.length ?? 0,
        },
      ]
    : []),
])

const stats = computed(() => {
  const r = reports.data.value
  const s = shown.value
  // 結束的人數＝達成目標後結束（completed）＋回合用完／提早結束／老師結束（ended），都有報告
  const finishedCount = r ? r.completed_count + (r.ended_count ?? 0) : 0
  return [
    {
      label: t('perspective.completed'),
      value: r ? `${finishedCount}/${r.class_size}` : '—',
      icon: GroupIcon,
    },
    {
      label: t('perspective.readyReports'),
      value: r ? `${r.ready_count}/${finishedCount}` : '—',
      icon: FileIcon,
    },
    {
      label: t('perspective.groups'),
      value: s ? String(s.groups.length) : '—',
      icon: DoughnutIcon,
    },
  ]
})

// 整理摘要
const generateError = ref('')
/** 還在對話階段：第一次要先結束對話 */
const isFirstSummary = computed(() => summary.data.value?.topic_status === 'conversation')
const canGenerate = computed(() => isTeacher.value)
// 助教不呼叫 summary／reports（後端是老師專用），改顯示說明；course 還沒載入時先不顯示
const showTaNotice = computed(() => !!course.value && !isTeacher.value)

function refreshAll() {
  void queryClient.invalidateQueries({ queryKey: ['topics', topicId.value, 'summary'] })
  void queryClient.invalidateQueries({ queryKey: summaryKeys.reports(topicId.value) })
  void queryClient.invalidateQueries({ queryKey: summaryKeys.conversation(topicId.value) })
  void queryClient.invalidateQueries({ queryKey: courseKeys.topics(courseId.value) })
}

// 第一次：結束對話（先查還有幾個對話開著，跟老師確認）
const closeOpen = ref(false)
const closeError = ref('')
const conversation = useQuery({
  queryKey: computed(() => summaryKeys.conversation(topicId.value)),
  queryFn: () => summariesApi.conversationStatus(topicId.value),
  enabled: () => isTeacher.value && isFirstSummary.value,
})
const openCount = computed(() => conversation.data.value?.open_dialogue_count ?? 0)
async function askClose() {
  closeError.value = ''
  closeOpen.value = true
  // 金鑰可能剛在別的分頁設定或移除
  await Promise.all([conversation.refetch(), refetchCourse()])
}
const closeConversation = useMutation({
  mutationFn: () => summariesApi.endConversation(topicId.value),
  onSuccess: () => {
    closeOpen.value = false
    generateError.value = ''
    refreshAll()
  },
  onError: (err) => (closeError.value = getApiErrorMessage(err, t('perspective.closeFailed'))),
})

// 之後：重新整理摘要（背景處理，回來的是 pending）；帶 guidance 是依照 AI 討論的結果重新分類（#307）
const generate = useMutation({
  mutationFn: (guidance?: string) => summariesApi.generate(topicId.value, guidance),
  onSuccess: async (result) => {
    generateError.value = ''
    const queryKey = summaryKeys.summary(topicId.value)
    // 送出前就開始的讀取會帶回「已完成」，不能蓋掉剛開始的整理
    await queryClient.cancelQueries({ queryKey })
    // 回應裡沒有摘要：只換進度，目前的草稿和還沒儲存的文字留在畫面上
    queryClient.setQueryData<TeacherSummaryResponse>(queryKey, (old) =>
      old ? { ...old, preparation_status: result.preparation_status } : result,
    )
    refreshAll()
  },
  onError: (err) =>
    (generateError.value = getApiErrorMessage(err, t('perspective.generateFailed'))),
})

/**
 * 還沒有摘要時的按鈕：還在對話階段 → 結束對話並整理；
 * 對話已經結束但第一版整理失敗 → 再呼叫一次 end-conversation（後端會重試）
 */
function onGenerate() {
  generateError.value = ''
  if (isFirstSummary.value) void askClose()
  else closeConversation.mutate()
}
function regenerate(guidance?: string) {
  generateError.value = ''
  refreshDone.value = false
  generate.mutate(guidance)
}
// 整理完成的通知：留到下一次整理、發布或捨棄
const refreshDone = ref(false)
watch([topicId, preparing], ([topic, now], [previousTopic, before]) => {
  if (topic !== previousTopic) refreshDone.value = false
  else if (before && !now) refreshDone.value = summary.data.value?.preparation_status === 'ready'
})
const busy = computed(
  () => preparing.value || generate.isPending.value || closeConversation.isPending.value,
)
const generateLabel = computed(() =>
  busy.value
    ? t('perspective.summarizing')
    : isFirstSummary.value
      ? t('perspective.endAndGenerate')
      : t('perspective.retryPrepare'),
)
/** 與 AI 討論分類：只給老師，在編輯畫面顯示。唯讀或收起時只是藏起來，對話和打到一半的字都還在 */
const hasDiscussion = computed(
  () => isTeacher.value && summary.data.value?.topic_status === 'summary' && !!latest.value,
)
// 跟學生對話頁的查詢小幫手一樣：大螢幕預設打開，小螢幕預設收起
const discussionOpen = ref(
  typeof window !== 'undefined' && !!window.matchMedia?.('(min-width: 1024px)').matches,
)
const showDiscussion = computed(
  () => hasDiscussion.value && !readVersion.value && discussionOpen.value,
)
const discussionPanel =
  useTemplateRef<InstanceType<typeof SummaryDiscussionPanel>>('discussionPanel')
// 藏起來時不能捲動：打開後才捲到最新一則
watch(
  showDiscussion,
  (shown) => {
    if (shown) discussionPanel.value?.showLatest()
  },
  { flush: 'post' },
)
function closeDiscussion() {
  discussionOpen.value = false
  document.getElementById('summary-discussion-toggle')?.focus()
}

const closeDescription = computed(() =>
  keyMissing.value
    ? t('perspective.closeNoKey', { count: openCount.value })
    : openCount.value > 0
      ? t('perspective.closeDescriptionOpen', { count: openCount.value })
      : t('perspective.closeDescription'),
)
</script>

<template>
  <div :class="pageClass">
    <PageTitle
      :title="t('perspective.title')"
      :breadcrumbs="[
        { label: t('common.myCourses'), to: { name: 'TeacherCourses' } },
        {
          label: course?.name ?? t('common.course'),
          to: { name: 'TeacherCourse', params: { courseId } },
        },
      ]"
    />

    <div class="mt-[23px] flex flex-wrap items-center justify-between gap-3">
      <h2 class="min-w-0 text-h1-title text-foreground">{{ activityTitle }}</h2>
      <RouterLink
        v-if="topic?.topic_status === 'setup' && can('edit_topics')"
        :to="{ name: 'TeacherActivitySetup', params: { courseId, topicId } }"
        class="rounded text-body-lg text-muted-foreground underline outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >{{ t('perspective.editSetup') }}</RouterLink
      >
      <Button
        v-if="canGenerate && summary.data.value && !latest"
        :disabled="busy"
        @click="onGenerate"
      >
        <SpinnerIcon v-if="busy" class="animate-spin" />
        <RefreshIcon v-else />
        {{ generateLabel }}
      </Button>
    </div>
    <ActivityModel v-if="setup.data.value" class="mt-1" :model-id="setup.data.value.model_id" />
    <!-- 核心問題放在標題列外面，填滿整個寬度，不跟按鈕搶位置 -->
    <template v-if="coreQuestion">
      <p
        id="core-question"
        ref="questionEl"
        class="mt-2 text-body-lg text-muted-foreground"
        :class="!questionExpanded && 'line-clamp-2'"
      >
        {{ coreQuestion }}
      </p>
      <button
        v-if="questionOverflows || questionExpanded"
        type="button"
        class="mt-1 rounded text-body text-muted-foreground underline outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
        aria-controls="core-question"
        :aria-expanded="questionExpanded"
        @click="questionExpanded = !questionExpanded"
      >
        {{ questionExpanded ? t('perspective.collapseQuestion') : t('perspective.expandQuestion') }}
      </button>
    </template>
    <DefineNotices>
      <AppBanner v-if="preparing || generate.isPending.value" type="progress" class="mt-4">
        {{
          summary.data.value?.summary
            ? t('perspective.refreshingHint')
            : t('perspective.generatingHint')
        }}
      </AppBanner>
      <AppBanner v-else-if="refreshDone" type="success" class="mt-4">
        {{ t('perspective.refreshDone') }}
        <button
          v-if="readVersion"
          type="button"
          class="rounded font-bold underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          @click="startEdit"
        >
          {{ t('perspective.viewDraft') }}
        </button>
      </AppBanner>
      <AppBanner v-if="prepareFailed && !busy" type="error" class="mt-2">
        {{
          keyMissing
            ? t('perspective.prepareNoKey')
            : latest
              ? t('perspective.refreshFailed')
              : t('perspective.prepareFailed')
        }}
        <RouterLink
          v-if="keyMissing && canSetKey"
          :to="{ name: 'TeacherAiSettings' }"
          class="font-bold underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >{{ t('setup.apiKeyReminderLink') }}</RouterLink
        >
      </AppBanner>
      <AppBanner v-if="generateError" type="error" class="mt-2">{{ generateError }}</AppBanner>
    </DefineNotices>
    <SummaryNotices v-if="!latest" />

    <dl class="mt-4 grid grid-cols-3 gap-2 sm:gap-4">
      <StatTile
        v-for="s in stats"
        :key="s.label"
        :label="s.label"
        :value="s.value"
        :icon="s.icon"
      />
    </dl>

    <TabNav v-model="tab" class="mt-4" :items="tabs" :label="t('perspective.tabs')" />
    <SummaryNotices v-if="latest" />

    <ComingSoon v-if="showTaNotice" class="mt-4" :title="t('perspective.taNoAccess')" />
    <section v-else class="mt-4">
      <!-- 用 v-show：切到學生報告再回來，還沒儲存的文字和 AI 討論都還在 -->
      <div
        v-show="tab === 'summary'"
        :class="showDiscussion && 'items-start gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_380px]'"
      >
        <QueryState
          :loading="summary.isPending.value"
          :error="summary.error.value"
          :error-text="t('perspective.summaryError')"
          @retry="summary.refetch()"
        >
          <QueryState
            v-if="latest && readVersion"
            :loading="!readSummary && !read.error.value"
            :error="readSummary ? null : read.error.value"
            :error-text="t('perspective.summaryError')"
            @retry="read.refetch()"
          >
            <SummaryReadOnly
              v-if="readSummary"
              :summary="readSummary"
              :old="readVersion !== liveVersion"
            >
              <template #version>
                <SummaryVersionSelect v-model="selectedVersion" v-bind="versionProps" />
              </template>
              <template v-if="readVersion === liveVersion" #actions>
                <Button variant="secondary" @click="askWithdraw">
                  <CloseRingIcon /> {{ t('perspective.withdraw') }}
                </Button>
                <Button id="summary-edit" @click="startEdit">
                  <EditIcon /> {{ t('common.edit') }}
                </Button>
              </template>
            </SummaryReadOnly>
          </QueryState>
          <!-- 看其他版本時只是藏起來，還沒儲存的文字會留著 -->
          <div
            v-if="showEditor"
            v-show="!readVersion"
            ref="editorEl"
            tabindex="-1"
            class="min-w-0 outline-none"
          >
            <SummaryReviewTab
              :key="topicId"
              v-model:dirty="dirty"
              :topic-id="topicId"
              :data="summary.data.value!"
              :locked="busy"
              :after-publish="afterPublish"
              :after-discard="afterDiscard"
              @cancel="stopEdit"
            >
              <template #version>
                <SummaryVersionSelect v-model="selectedVersion" v-bind="versionProps" />
              </template>
              <template v-if="hasDiscussion" #actions>
                <Button
                  id="summary-discussion-toggle"
                  variant="secondary"
                  :title="
                    discussionOpen
                      ? t('perspective.discussion.closeLabel')
                      : t('perspective.discussion.openLabel')
                  "
                  :aria-expanded="discussionOpen"
                  aria-controls="summary-discussion"
                  @click="discussionOpen = !discussionOpen"
                >
                  <ChatIcon /> {{ t('perspective.discussion.open') }}
                </Button>
              </template>
            </SummaryReviewTab>
          </div>
          <ComingSoon
            v-if="!latest"
            :title="preparing ? t('perspective.preparingTitle') : t('perspective.noSummaryTitle')"
          >
            {{
              preparing
                ? t('perspective.generatingHint')
                : summary.data.value?.topic_status === 'summary'
                  ? t('perspective.noSummaryClosed')
                  : t('perspective.noSummaryDescription')
            }}
          </ComingSoon>
        </QueryState>
        <aside
          v-if="hasDiscussion"
          v-show="showDiscussion"
          id="summary-discussion"
          class="fixed inset-x-0 bottom-0 z-30 flex h-[70dvh] flex-col p-2 pr-[max(0.5rem,env(safe-area-inset-right))] pb-[max(0.5rem,env(safe-area-inset-bottom))] pl-[max(0.5rem,env(safe-area-inset-left))] lg:sticky lg:inset-auto lg:top-4 lg:z-auto lg:h-[680px] lg:max-h-[calc(100dvh-2rem)] lg:p-0"
        >
          <SummaryDiscussionPanel
            :key="discussionKey"
            ref="discussionPanel"
            class="h-full"
            :topic-id="topicId"
            :preparing="preparing"
            :failed="prepareFailed"
            :regrouping="generate.isPending.value"
            @regroup="regenerate"
            @close="closeDiscussion"
          />
        </aside>
      </div>
      <QueryState
        v-if="tab === 'reports'"
        :loading="reports.isPending.value"
        :error="reports.error.value"
        :error-text="t('perspective.reportsError')"
        @retry="reports.refetch()"
      >
        <StudentReportsTab
          v-if="reports.data.value"
          v-model:group="group"
          :data="reports.data.value"
          :groups="groups"
        />
      </QueryState>
    </section>

    <ConfirmDialog
      v-model:open="withdrawOpen"
      :title="t('perspective.withdrawTitle')"
      :description="t('perspective.withdrawDescription')"
      :confirm-text="t('perspective.withdraw')"
      :loading="withdraw.isPending.value"
      :error="
        withdraw.error.value
          ? getApiErrorMessage(withdraw.error.value, t('perspective.withdrawFailed'))
          : ''
      "
      destructive
      @confirm="withdraw.mutate()"
    />
    <ConfirmDialog
      v-model:open="guard.open.value"
      :title="t('setup.leaveTitle')"
      :description="t('perspective.discardDescription')"
      :confirm-text="t('setup.leave')"
      :cancel-text="t('setup.stay')"
      destructive
      confirm-first
      @confirm="guard.leave()"
    />
    <ConfirmDialog
      v-model:open="closeOpen"
      :title="keyMissing ? t('perspective.closeNoKeyTitle') : t('perspective.closeTitle')"
      :description="closeDescription"
      :confirm-text="t('perspective.closeConfirm')"
      :loading="closeConversation.isPending.value || conversation.isFetching.value"
      :error="closeError"
      destructive
      @confirm="closeConversation.mutate()"
    />
  </div>
</template>
