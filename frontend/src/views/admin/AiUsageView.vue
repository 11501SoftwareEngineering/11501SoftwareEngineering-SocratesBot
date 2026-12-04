<script setup lang="ts">
/**
 * 管理員：AI 用量與事件。風格跟老師「AI 用量與金鑰」頁一樣（白色卡片、數字格、表格），內容是全系統的：
 *   本月總覽：請求次數、總 Token、花費、失敗次數、使用中的老師
 *   依老師：每位老師的請求次數、Token、花費、失敗次數（花費高的在前），點名字到該老師的帳號
 *   AI 事件：之後放每次 AI 呼叫的紀錄，目前先佔位
 * API：GET /admin/ai/usage
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'
import { formatUsd } from '@/api/ai'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import AppBanner from '@/components/common/AppBanner.vue'
import ComingSoon from '@/components/common/ComingSoon.vue'
import { RefreshIcon, SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { cardClass } from '@/lib/ui'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const usage = useQuery({ queryKey: adminConsoleKeys.aiUsage, queryFn: adminConsoleApi.getAiUsage })

/** 用量不明時後端回 null（不是 0），顯示「—」 */
const num = (n: number | null | undefined) => (n == null ? '—' : n.toLocaleString('en-US'))
const month = computed(() => {
  const [y, m] = (usage.data.value?.month ?? '').split('-')
  return y && m ? t('ai.month', { y, m: Number(m) }) : ''
})
const updatedAt = computed(() => {
  const at = usage.data.value?.updated_at
  if (!at) return t('ai.noData')
  const d = new Date(at)
  const pad = (n: number) => String(n).padStart(2, '0')
  return t('ai.updatedAt', {
    time: `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`,
  })
})
const tiles = computed(() => {
  const u = usage.data.value
  return [
    { key: 'requests', label: t('ai.requests'), value: num(u?.request_count) },
    { key: 'tokens', label: t('ai.totalTokens'), value: num(u?.total_tokens) },
    { key: 'cost', label: t('ai.cost'), value: formatUsd(u?.cost_usd) },
    { key: 'failed', label: t('adminConsole.ai.failed'), value: num(u?.failed_count) },
    { key: 'teachers', label: t('adminConsole.ai.activeTeachers'), value: num(u?.teacher_count) },
  ]
})
const teachers = computed(() => usage.data.value?.teachers ?? [])

const sectionClass = [cardClass, 'flex flex-col gap-4 p-[30px]']
</script>

<template>
  <div class="flex flex-col gap-6">
    <AdminPageTitle :title="t('adminConsole.ai.title')" />

    <!-- 本月總覽 -->
    <section :class="sectionClass" aria-labelledby="admin-usage-title">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <h2 id="admin-usage-title" class="flex items-baseline gap-3 text-h2-title text-foreground">
          {{ t('ai.thisMonth') }} <span class="text-body text-muted-foreground">{{ month }}</span>
        </h2>
        <div class="flex items-center gap-3">
          <span class="text-body text-muted-foreground">{{ updatedAt }}</span>
          <Button variant="secondary" :disabled="usage.isFetching.value" @click="usage.refetch()">
            <SpinnerIcon v-if="usage.isFetching.value" class="animate-spin" />
            <RefreshIcon v-else />
            {{ t('ai.refresh') }}
          </Button>
        </div>
      </div>
      <AppBanner v-if="usage.error.value" type="error">
        {{ getApiErrorMessage(usage.error.value, t('ai.usageError')) }}
      </AppBanner>
      <dl class="grid grid-cols-2 gap-4 sm:grid-cols-5">
        <div v-for="tile in tiles" :key="tile.key" class="rounded-lg bg-background px-4 py-3">
          <dt class="text-body text-muted-foreground">{{ tile.label }}</dt>
          <dd class="text-h2-title text-foreground" :data-testid="`tile-${tile.key}`">
            {{ tile.value }}
          </dd>
        </div>
      </dl>
      <p class="text-body text-muted-foreground">{{ t('adminConsole.ai.usageNote') }}</p>
    </section>

    <!-- 依老師 -->
    <section :class="sectionClass" aria-labelledby="admin-usage-teachers-title">
      <h2 id="admin-usage-teachers-title" class="text-h2-title text-foreground">
        {{ t('adminConsole.ai.byTeacher') }}
      </h2>
      <p v-if="teachers.length === 0" class="text-body text-muted-foreground">
        {{ t('adminConsole.ai.noUsage') }}
      </p>
      <table v-else class="w-full text-left text-body text-foreground">
        <thead class="text-muted-foreground">
          <tr>
            <th scope="col" class="w-2/6 py-1 font-normal">{{ t('roles.TEACHER') }}</th>
            <th scope="col" class="w-1/6 py-1 font-normal">{{ t('ai.requests') }}</th>
            <th scope="col" class="w-1/6 py-1 font-normal">{{ t('ai.totalTokens') }}</th>
            <th scope="col" class="w-1/6 py-1 font-normal">{{ t('ai.cost') }}</th>
            <th scope="col" class="w-1/6 py-1 font-normal">{{ t('adminConsole.ai.failed') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in teachers" :key="row.teacher.id">
            <th scope="row" class="py-1 font-normal">
              <RouterLink
                :to="{ name: 'AdminUser', params: { userId: row.teacher.id } }"
                class="rounded underline-offset-4 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                {{ row.teacher.name }}
              </RouterLink>
            </th>
            <td class="py-1">{{ num(row.request_count) }}</td>
            <td class="py-1">{{ num(row.total_tokens) }}</td>
            <td class="py-1">{{ formatUsd(row.cost_usd) }}</td>
            <td class="py-1">{{ num(row.failed_count) }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <!-- AI 事件（預留，之後放每次 AI 呼叫的紀錄） -->
    <section :class="sectionClass" aria-labelledby="admin-ai-events-title">
      <h2 id="admin-ai-events-title" class="text-h2-title text-foreground">
        {{ t('adminConsole.ai.eventsTitle') }}
      </h2>
      <ComingSoon :title="t('adminConsole.ai.eventsComingSoon')">
        {{ t('adminConsole.ai.eventsDescription') }}
      </ComingSoon>
    </section>
  </div>
</template>
