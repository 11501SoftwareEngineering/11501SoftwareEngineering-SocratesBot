<script setup lang="ts">
/**
 * 管理員 AI 頁的分頁一「老師使用狀況」：每位老師一列（含沒設定 API、沒用過的老師）。
 *   老師欄顯示帳號；點下去切到事件列表並篩選這位老師
 *   欄位：呼叫次數、系統 key tokens、系統 key 成本、自有 API key（已設定／尚未設定）、失敗率、最後使用時間
 *   tokens 與成本只算系統 key；老師自有 key 的用量只有老師本人看得到，這裡不顯示
 *   點表頭排序，再點一次反過來；沒有資料（—）的永遠排最後
 * 日期範圍（預設全部時間）和排序都放在網址（?from=&to=&sort=&dir=）。
 * API：GET /admin/ai/teachers
 */
import { computed } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'
import { formatUsd } from '@/api/ai'
import { adminConsoleApi, adminConsoleKeys, type AdminAiTeacherRow } from '@/api/adminConsole'
import DateRangeFilter from '@/components/admin/DateRangeFilter.vue'
import QueryState from '@/components/common/QueryState.vue'
import { ChevronDownIcon } from '@/components/icons'
import { useRouteQuery } from '@/composables/useRouteQuery'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { cn, formatDateTime } from '@/lib/utils'
import { useI18n } from 'vue-i18n'
import { formatCount, formatRate, isDateRangeOrdered } from './aiFormat'

const { t } = useI18n()
const query = useRouteQuery()

const from = query.text('from')
const to = query.text('to')

const SORT_KEYS = [
  'teacher',
  'request_count',
  'server_tokens',
  'server_cost_usd',
  'api_key_configured',
  'failure_rate',
  'last_used_at',
] as const
type SortKey = (typeof SORT_KEYS)[number]
const sort = query.oneOf<SortKey>('sort', SORT_KEYS, 'server_cost_usd')
const dir = query.oneOf<'asc' | 'desc'>('dir', ['asc', 'desc'], 'desc')

const params = computed(() => ({ start: from.value || undefined, end: to.value || undefined }))
const teachers = useQuery({
  queryKey: computed(() => adminConsoleKeys.aiTeachers(params.value)),
  queryFn: () => adminConsoleApi.getAiTeachers(params.value),
  enabled: computed(() => isDateRangeOrdered(from.value, to.value)),
  placeholderData: keepPreviousData,
})

function sortValue(row: AdminAiTeacherRow, key: SortKey): string | number | null {
  if (key === 'teacher') return row.teacher.account_id
  if (key === 'last_used_at') return row.last_used_at ? Date.parse(row.last_used_at) : null
  if (key === 'api_key_configured') return row.api_key_configured ? 1 : 0
  return row[key]
}

const rows = computed(() => {
  const list = [...(teachers.data.value ?? [])]
  const sign = dir.value === 'asc' ? 1 : -1
  return list.sort((a, b) => {
    const x = sortValue(a, sort.value)
    const y = sortValue(b, sort.value)
    // 沒有資料的永遠排最後，不管升冪降冪
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
    if (typeof x === 'string' && typeof y === 'string') return sign * x.localeCompare(y)
    return sign * (Number(x) - Number(y))
  })
})

const columns = computed(() => [
  { key: 'teacher' as const, label: t('adminConsole.ai.columns.teacher') },
  { key: 'request_count' as const, label: t('adminConsole.ai.columns.requests') },
  { key: 'server_tokens' as const, label: t('adminConsole.ai.columns.serverTokens') },
  { key: 'server_cost_usd' as const, label: t('adminConsole.ai.columns.serverCost') },
  { key: 'api_key_configured' as const, label: t('adminConsole.ai.columns.ownKey') },
  { key: 'failure_rate' as const, label: t('adminConsole.ai.columns.failureRate') },
  { key: 'last_used_at' as const, label: t('adminConsole.ai.columns.lastUsed') },
])

function toggleSort(key: SortKey) {
  if (sort.value === key) {
    dir.value = dir.value === 'asc' ? 'desc' : 'asc'
    return
  }
  sort.value = key
  // 帳號預設 A→Z，數字預設由大到小
  dir.value = key === 'teacher' ? 'asc' : 'desc'
}

function ariaSort(key: SortKey) {
  if (sort.value !== key) return 'none'
  return dir.value === 'asc' ? 'ascending' : 'descending'
}

/** 點老師：切到事件列表並篩選這位老師，沿用目前的日期範圍 */
const eventsLink = (row: AdminAiTeacherRow) => ({
  name: 'AdminAi',
  query: {
    tab: 'events',
    teacher: row.teacher.id,
    ...(from.value && { from: from.value }),
    ...(to.value && { to: to.value }),
  },
})
</script>

<template>
  <section :class="[cardClass, 'flex flex-col gap-4 p-[30px]']" aria-labelledby="ai-teachers-title">
    <h2 id="ai-teachers-title" class="sr-only">{{ t('adminConsole.ai.tabs.teachers') }}</h2>
    <div class="flex flex-wrap items-center justify-between gap-3">
      <p class="text-body text-muted-foreground">{{ t('adminConsole.ai.attributionNote') }}</p>
      <DateRangeFilter v-model:from="from" v-model:to="to" />
    </div>

    <QueryState
      :loading="teachers.isPending.value"
      :error="teachers.error.value"
      :empty="rows.length === 0"
      :empty-text="t('adminConsole.ai.noTeachers')"
      :error-text="t('adminConsole.ai.teachersError')"
      @retry="teachers.refetch()"
    >
      <div class="-mx-3 overflow-x-auto">
        <table :class="[tableClass.table, 'min-w-[760px]']">
          <thead :class="tableClass.head">
            <tr>
              <th
                v-for="column in columns"
                :key="column.key"
                scope="col"
                :aria-sort="ariaSort(column.key)"
                :class="tableClass.th"
              >
                <button
                  type="button"
                  :class="
                    cn(
                      'inline-flex items-center gap-1 rounded outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50',
                      sort === column.key && 'font-bold text-foreground',
                    )
                  "
                  :data-testid="`sort-${column.key}`"
                  @click="toggleSort(column.key)"
                >
                  {{ column.label }}
                  <ChevronDownIcon
                    aria-hidden="true"
                    :class="
                      cn(
                        'size-4 transition-transform',
                        sort === column.key ? 'opacity-100' : 'opacity-0',
                        sort === column.key && dir === 'asc' && 'rotate-180',
                      )
                    "
                  />
                </button>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.teacher.id" :class="tableClass.row">
              <th scope="row" :class="[tableClass.td, 'font-normal']">
                <RouterLink
                  :to="eventsLink(row)"
                  :class="tableLinkClass"
                  :title="row.teacher.name"
                  :aria-label="
                    t('adminConsole.ai.viewTeacherEvents', { account: row.teacher.account_id })
                  "
                >
                  {{ row.teacher.account_id }}
                </RouterLink>
              </th>
              <td :class="tableClass.td">{{ formatCount(row.request_count) }}</td>
              <td :class="tableClass.td">{{ formatCount(row.server_tokens) }}</td>
              <td :class="tableClass.td">{{ formatUsd(row.server_cost_usd) }}</td>
              <td :class="tableClass.td" data-testid="own-key">
                <template v-if="row.api_key_configured">
                  {{ t('adminConsole.ai.columns.apiKeySet') }}
                </template>
                <span v-else class="text-muted-foreground">
                  {{ t('adminConsole.ai.noApiKey') }}
                </span>
              </td>
              <td :class="tableClass.td">{{ formatRate(row.failure_rate) }}</td>
              <td :class="tableClass.td">{{ formatDateTime(row.last_used_at) || '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </QueryState>
  </section>
</template>
