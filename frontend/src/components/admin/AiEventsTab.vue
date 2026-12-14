<script setup lang="ts">
/**
 * 管理員 AI 頁的分頁二「事件列表」：每次 AI 呼叫一列（重試、換 key 的每一次都算），新的在前。
 *   老師一律顯示帳號（跟老師使用狀況一樣），滑過顯示名字
 *   篩選列：日期範圍、老師、課程、狀態（成功／失敗）、階段；全部放在網址，換條件時回第 1 頁
 *   課程要先選老師才能選（選項是這位老師開的課），換老師時課程清回「全部」
 *   統計：呼叫次數、自有 key tokens、系統 key tokens、系統 key 成本、失敗率；符合篩選條件的全部事件（不只這一頁）；狀態篩選不是「全部」時，失敗率沒有意義，顯示「—」
 *   不顯示用的是哪一種 key；老師自有 key 的成本格留白（花費只有老師本人看得到）
 *   「對話／活動」欄：點活動名稱篩選這個活動的呼叫（?topic=），學生端的呼叫可以「查看對話」
 *   網址上的 ?topic= 或 ?session= 會顯示成可以清除的篩選標籤
 *   每列的「詳細」打開 AI 呼叫詳細（送給 AI 的內容和回應）
 * API：GET /admin/ai/events、GET /admin/ai/teachers（老師選單）、GET /admin/users/{id}（課程選單）
 */
import { computed, ref } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'
import { formatUsd, USAGE_STAGES, type UsageStage } from '@/api/ai'
import {
  ADMIN_PAGE_SIZE,
  adminConsoleApi,
  adminConsoleKeys,
  type AdminAiEventParams,
  type AdminAiStatus,
} from '@/api/adminConsole'
import AdminPagination from '@/components/admin/AdminPagination.vue'
import AiEventDetailDialog from '@/components/admin/AiEventDetailDialog.vue'
import DateRangeFilter from '@/components/admin/DateRangeFilter.vue'
import QueryState from '@/components/common/QueryState.vue'
import AppSelect from '@/components/form/AppSelect.vue'
import { CloseRingIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { useRouteQuery } from '@/composables/useRouteQuery'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { formatDateTime } from '@/lib/utils'
import { useI18n } from 'vue-i18n'
import {
  errorReasonLabel,
  formatCount,
  formatLatency,
  formatRate,
  isDateRangeOrdered,
} from './aiFormat'

const { t } = useI18n()
const query = useRouteQuery()

/** reka-ui 的 Select 不接受空字串，「全部」用 all 代表 */
const ALL = 'all'
const STATUSES = [ALL, 'success', 'failed'] as const
const STAGES = [ALL, ...USAGE_STAGES.map((s) => s.value)] as const

const from = query.text('from', { resetPage: true })
const to = query.text('to', { resetPage: true })
const teacherQuery = query.text('teacher', { resetPage: true })
const courseQuery = query.text('course', { resetPage: true })
const teacher = computed<string>({
  get: () => teacherQuery.value || ALL,
  set: (value) => {
    teacherQuery.value = value === ALL ? '' : value
    courseQuery.value = ''
  },
})
/** 沒選老師時課程一定是「全部」（網址上殘留的 course 也不算） */
const course = computed<string>({
  get: () => (teacher.value !== ALL && courseQuery.value) || ALL,
  set: (value) => (courseQuery.value = value === ALL ? '' : value),
})
const topicQuery = query.text('topic', { resetPage: true })
const sessionQuery = query.text('session', { resetPage: true })
const status = query.oneOf('status', STATUSES, ALL, { resetPage: true })
const stage = query.oneOf<(typeof STAGES)[number]>('stage', STAGES, ALL, { resetPage: true })
const page = query.page()

const teacherList = useQuery({
  queryKey: adminConsoleKeys.aiTeachers({}),
  queryFn: () => adminConsoleApi.getAiTeachers(),
})
const teacherOptions = computed(() => [
  { value: ALL, label: t('adminConsole.ai.filters.allTeachers') },
  ...(teacherList.data.value ?? [])
    .map((row) => ({ value: row.teacher.id, label: row.teacher.account_id }))
    .sort((a, b) => a.label.localeCompare(b.label)),
])
const teacherDetail = useQuery({
  queryKey: computed(() => adminConsoleKeys.user(teacherQuery.value)),
  queryFn: () => adminConsoleApi.getUser(teacherQuery.value),
  enabled: computed(() => !!teacherQuery.value),
})
/** AI 呼叫算在開課老師身上，所以只列這位老師授課的課 */
const courseOptions = computed(() => [
  { value: ALL, label: t('adminConsole.ai.filters.allCourses') },
  ...(teacher.value === ALL ? [] : (teacherDetail.data.value?.courses ?? []))
    .filter((c) => c.course_role === 'TEACHER')
    .map((c) => ({ value: c.course_id, label: c.course_name })),
])
const statusOptions = computed(() => [
  { value: ALL, label: t('adminConsole.ai.filters.allStatuses') },
  { value: 'success' as const, label: t('adminConsole.ai.status.success') },
  { value: 'failed' as const, label: t('adminConsole.ai.status.failed') },
])
const stageOptions = computed(() => [
  { value: ALL, label: t('adminConsole.ai.filters.allStages') },
  ...USAGE_STAGES,
])

const params = computed<AdminAiEventParams>(() => ({
  start: from.value || undefined,
  end: to.value || undefined,
  teacher_id: teacher.value === ALL ? undefined : teacher.value,
  course_id: course.value === ALL ? undefined : course.value,
  topic_id: topicQuery.value || undefined,
  session_id: sessionQuery.value || undefined,
  status: status.value === ALL ? undefined : status.value,
  stage: stage.value === ALL ? undefined : (stage.value as UsageStage),
  page: page.value,
  page_size: ADMIN_PAGE_SIZE,
}))
const events = useQuery({
  queryKey: computed(() => adminConsoleKeys.aiEvents(params.value)),
  queryFn: () => adminConsoleApi.getAiEvents(params.value),
  enabled: computed(() => isDateRangeOrdered(from.value, to.value)),
  placeholderData: keepPreviousData,
})
const items = computed(() => events.data.value?.items ?? [])

/** 網址上的活動／對話篩選，顯示成可以清除的標籤；活動名稱從列表裡找 */
const scopeChips = computed(() => {
  const chips = []
  if (topicQuery.value) {
    const title = items.value.find((e) => e.topic?.id === topicQuery.value)?.topic?.title
    chips.push({
      key: 'topic',
      label: title
        ? t('adminConsole.ai.filters.topicNamed', { title })
        : t('adminConsole.ai.filters.topic'),
      clear: () => (topicQuery.value = ''),
    })
  }
  if (sessionQuery.value) {
    chips.push({
      key: 'session',
      label: t('adminConsole.ai.filters.session'),
      clear: () => (sessionQuery.value = ''),
    })
  }
  return chips
})
/** 點活動名稱：只看這個活動的呼叫，其他篩選不變 */
const topicLink = (topicId: string) => ({
  name: 'AdminAi',
  query: { tab: 'events', topic: topicId },
})

const detailId = ref<string | null>(null)

const tiles = computed(() => {
  const s = events.data.value?.stats
  return [
    {
      key: 'requests',
      label: t('adminConsole.ai.columns.requests'),
      value: formatCount(s?.request_count),
    },
    {
      key: 'teacherTokens',
      label: t('adminConsole.ai.columns.teacherTokens'),
      value: formatCount(s?.teacher_tokens),
    },
    {
      key: 'serverTokens',
      label: t('adminConsole.ai.columns.serverTokens'),
      value: formatCount(s?.server_tokens),
    },
    {
      key: 'serverCost',
      label: t('adminConsole.ai.columns.serverCost'),
      value: formatUsd(s?.server_cost_usd),
    },
    {
      key: 'failureRate',
      label: t('adminConsole.ai.columns.failureRate'),
      // 只看成功或只看失敗時，失敗率沒有意義
      value: status.value === ALL ? formatRate(s?.failure_rate) : '—',
    },
  ]
})

const stageLabel = (value: UsageStage) =>
  USAGE_STAGES.find((s) => s.value === value)?.label ?? value
/** 狀態用字色區分（跟帳號的「待修改密碼」一樣，不加底色）：失敗紅褐色、進行中淺色 */
const statusClass = (value: AdminAiStatus) =>
  value === 'failed' ? 'text-destructive-dark' : value === 'pending' ? 'text-muted-foreground' : ''
</script>

<template>
  <section :class="[cardClass, 'flex flex-col gap-4 p-[30px]']" aria-labelledby="ai-events-title">
    <h2 id="ai-events-title" class="sr-only">{{ t('adminConsole.ai.tabs.events') }}</h2>

    <div
      class="flex flex-wrap items-center gap-3"
      role="group"
      :aria-label="t('adminConsole.ai.filters.label')"
    >
      <DateRangeFilter v-model:from="from" v-model:to="to" />
      <AppSelect
        v-model="teacher"
        size="sm"
        class="w-44"
        :label="t('adminConsole.ai.filters.teacher')"
        :options="teacherOptions"
      />
      <AppSelect
        v-model="course"
        size="sm"
        class="w-44"
        :label="t('adminConsole.ai.filters.course')"
        :options="courseOptions"
        :disabled="teacher === ALL"
      />
      <AppSelect
        v-model="status"
        size="sm"
        class="w-36"
        :label="t('adminConsole.ai.filters.status')"
        :options="statusOptions"
      />
      <AppSelect
        v-model="stage"
        size="sm"
        class="w-36"
        :label="t('adminConsole.ai.filters.stage')"
        :options="stageOptions"
      />
    </div>

    <div v-if="scopeChips.length" class="flex flex-wrap gap-2">
      <span
        v-for="chip in scopeChips"
        :key="chip.key"
        class="inline-flex items-center gap-1 rounded-full bg-secondary-light py-1 pl-3 pr-1 text-body"
        :data-testid="`scope-${chip.key}`"
      >
        {{ chip.label }}
        <button
          type="button"
          class="rounded-full p-1 outline-none hover:bg-background focus-visible:ring-[3px] focus-visible:ring-ring/50"
          :aria-label="t('adminConsole.ai.filters.clear', { label: chip.label })"
          @click="chip.clear()"
        >
          <CloseRingIcon aria-hidden="true" class="size-5" />
        </button>
      </span>
    </div>

    <dl class="grid grid-cols-2 gap-4 sm:grid-cols-5">
      <div v-for="tile in tiles" :key="tile.key" class="rounded-lg bg-background px-4 py-3">
        <dt class="text-body text-muted-foreground">{{ tile.label }}</dt>
        <dd class="text-h2-title text-foreground" :data-testid="`stat-${tile.key}`">
          {{ tile.value }}
        </dd>
      </div>
    </dl>

    <QueryState
      :loading="events.isPending.value"
      :error="events.error.value"
      :empty="items.length === 0"
      :empty-text="t('adminConsole.ai.noEvents')"
      :error-text="t('adminConsole.ai.eventsError')"
      @retry="events.refetch()"
    >
      <div class="-mx-3 overflow-x-auto">
        <table :class="[tableClass.table, 'min-w-[1120px]']">
          <thead :class="tableClass.head">
            <tr>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.time') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.teacher') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.course') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.scope') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.stage') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.model') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.status') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.tokens') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.cost') }}
              </th>
              <th scope="col" :class="tableClass.th">
                {{ t('adminConsole.ai.columns.latency') }}
              </th>
              <th scope="col" :class="tableClass.th">
                <span class="sr-only">{{ t('adminConsole.ai.columns.detail') }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="event in items" :key="event.id" :class="[tableClass.row, 'align-top']">
              <td :class="[tableClass.td, 'whitespace-nowrap']">
                {{ formatDateTime(event.started_at) }}
              </td>
              <td :class="tableClass.td" :title="event.teacher.name">
                {{ event.teacher.account_id }}
              </td>
              <td :class="tableClass.td">
                <template v-if="event.course">{{ event.course.name }}</template>
                <span v-else class="text-muted-foreground">—</span>
              </td>
              <td :class="[tableClass.td, 'max-w-56']" :data-testid="`scope-${event.id}`">
                <RouterLink
                  v-if="event.topic"
                  :to="topicLink(event.topic.id)"
                  :class="[tableLinkClass, 'line-clamp-2']"
                  :title="t('adminConsole.ai.viewActivityEvents', { title: event.topic.title })"
                >
                  {{ event.topic.title }}
                </RouterLink>
                <span v-else class="text-muted-foreground">—</span>
                <RouterLink
                  v-if="event.session_id"
                  :to="{ name: 'AdminSession', params: { sessionId: event.session_id } }"
                  :class="[tableLinkClass, 'mt-1 block text-caption']"
                >
                  {{ t('adminConsole.ai.viewConversation') }}
                </RouterLink>
              </td>
              <td :class="tableClass.td">
                {{ stageLabel(event.stage) }}
              </td>
              <td :class="[tableClass.td, 'max-w-48 truncate']" :title="event.model_id">
                {{ event.model_id }}
              </td>
              <td :class="tableClass.td">
                <span :class="statusClass(event.status)">
                  {{ t(`adminConsole.ai.status.${event.status}`) }}
                </span>
                <span
                  v-if="event.error_reason"
                  class="mt-1 block text-caption text-muted-foreground"
                  :data-testid="`reason-${event.id}`"
                >
                  {{ errorReasonLabel(event.error_reason) }}
                </span>
              </td>
              <td :class="tableClass.td">{{ formatCount(event.total_tokens) }}</td>
              <!-- 老師自有 key 的花費只有老師本人看得到：留白 -->
              <td :class="tableClass.td" :data-testid="`cost-${event.id}`">
                <template v-if="event.credential_source !== 'teacher'">
                  {{ formatUsd(event.cost_usd, 4) }}
                </template>
              </td>
              <td :class="tableClass.td">{{ formatLatency(event.latency_ms) }}</td>
              <td :class="tableClass.td">
                <Button
                  variant="secondary"
                  class="px-3 py-1 text-body"
                  :aria-label="
                    t('adminConsole.ai.viewDetailFor', { time: formatDateTime(event.started_at) })
                  "
                  :data-testid="`detail-${event.id}`"
                  @click="detailId = event.id"
                >
                  {{ t('adminConsole.ai.viewDetail') }}
                </Button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>

    <AiEventDetailDialog v-model:event-id="detailId" />

    <AdminPagination
      v-if="events.data.value"
      v-model:page="page"
      :total="events.data.value.total"
      :page-size="events.data.value.page_size"
    />
  </section>
</template>
