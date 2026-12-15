<script setup lang="ts">
/**
 * 管理員：一次 AI 呼叫的詳細內容（從事件列表打開）。
 *   上方：時間、老師、課程、活動、階段／任務、模型、狀態、耗時、tokens、成本
 *   不顯示用的是哪一種 key、不連到學生的對話；老師自有 key 的呼叫不列成本
 *   下方只顯示原始內容：送給 AI 的 JSON 和 AI 回傳的原始回應，不整理成學生畫面看到的樣子
 *   原始內容只保留 retention_days 天，過期後顯示提示；金鑰一律已遮蔽
 * eventId 有值就打開；關掉時設回 null。
 * API：GET /admin/ai/events/{id}
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { formatUsd, USAGE_STAGES } from '@/api/ai'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import QueryState from '@/components/common/QueryState.vue'
import { Dialog, DialogScrollContent, DialogTitle } from '@/components/ui/dialog'
import { formatDateTime } from '@/lib/utils'
import { useI18n } from 'vue-i18n'
import { errorReasonLabel, formatCount, formatLatency } from './aiFormat'

const eventId = defineModel<string | null>('eventId', { default: null })

const { t } = useI18n()

const open = computed({
  get: () => eventId.value !== null,
  set: (value) => {
    if (!value) eventId.value = null
  },
})

const detail = useQuery({
  queryKey: computed(() => adminConsoleKeys.aiEvent(eventId.value ?? '')),
  queryFn: () => adminConsoleApi.getAiEvent(eventId.value!),
  enabled: computed(() => eventId.value !== null),
})
const event = computed(() => detail.data.value)

const pretty = (value: unknown) => JSON.stringify(value, null, 2)

/** 送給 AI 的原始 JSON，照原樣排版（不整理成學生畫面的樣子） */
const request = computed(() => {
  const body = event.value?.request_json
  return body ? pretty(body) : null
})

/** AI 的原始回應：是 JSON 就排版，不是就原樣顯示 */
const response = computed(() => {
  const text = event.value?.response_text
  if (text == null) return null
  try {
    return pretty(JSON.parse(text))
  } catch {
    return text
  }
})

const stageLabel = (value: string) => USAGE_STAGES.find((s) => s.value === value)?.label ?? value

const facts = computed(() => {
  const e = event.value
  if (!e) return []
  // 老師自有 key 的花費只有老師本人看得到：不列成本
  const cost =
    e.credential_source === 'teacher'
      ? []
      : [{ key: 'cost', label: t('adminConsole.ai.columns.cost'), value: formatUsd(e.cost_usd, 4) }]
  return [
    { key: 'time', label: t('adminConsole.ai.columns.time'), value: formatDateTime(e.started_at) },
    {
      key: 'teacher',
      label: t('adminConsole.ai.columns.teacher'),
      value: `${e.teacher.account_id}（${e.teacher.name}）`,
    },
    { key: 'course', label: t('adminConsole.ai.columns.course'), value: e.course?.name ?? '—' },
    { key: 'topic', label: t('adminConsole.ai.detail.activity'), value: e.topic?.title ?? '—' },
    {
      key: 'stage',
      label: t('adminConsole.ai.columns.stage'),
      value: `${stageLabel(e.stage)}（${e.task}）`,
    },
    { key: 'model', label: t('adminConsole.ai.columns.model'), value: e.model_id },
    {
      key: 'status',
      label: t('adminConsole.ai.columns.status'),
      value: e.error_reason
        ? `${t(`adminConsole.ai.status.${e.status}`)}（${errorReasonLabel(e.error_reason)}）`
        : t(`adminConsole.ai.status.${e.status}`),
    },
    {
      key: 'latency',
      label: t('adminConsole.ai.columns.latency'),
      value: formatLatency(e.latency_ms),
    },
    {
      key: 'tokens',
      label: t('adminConsole.ai.columns.tokens'),
      value: formatCount(e.total_tokens),
    },
    ...cost,
  ]
})

const blockClass =
  'max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-background p-3 font-mono text-caption text-foreground'
</script>

<template>
  <Dialog v-model:open="open">
    <DialogScrollContent class="max-w-[960px] bg-card p-6 pt-16 sm:p-10 sm:pt-16">
      <DialogTitle class="text-h2-title text-foreground">
        {{ t('adminConsole.ai.detail.title') }}
      </DialogTitle>
      <QueryState
        :loading="detail.isPending.value"
        :error="detail.error.value"
        :error-text="t('adminConsole.ai.detail.loadError')"
        @retry="detail.refetch()"
      >
        <div v-if="event" class="flex flex-col gap-6">
          <dl class="grid grid-cols-1 gap-x-6 gap-y-2 sm:grid-cols-2">
            <div v-for="fact in facts" :key="fact.key" class="flex gap-2 text-body">
              <dt class="shrink-0 text-muted-foreground">{{ fact.label }}</dt>
              <dd class="min-w-0 break-words text-foreground" :data-testid="`fact-${fact.key}`">
                {{ fact.value }}
              </dd>
            </div>
          </dl>
          <p
            v-if="event.payload_expired"
            class="rounded-lg bg-background p-4 text-body text-muted-foreground"
            data-testid="payload-expired"
          >
            {{ t('adminConsole.ai.detail.expired', { days: event.retention_days }) }}
          </p>
          <template v-else>
            <p class="text-caption text-muted-foreground">
              {{ t('adminConsole.ai.detail.redacted') }}
            </p>
            <section class="flex flex-col gap-3" aria-labelledby="ai-detail-request">
              <h3 id="ai-detail-request" class="text-body-lg font-bold text-foreground">
                {{ t('adminConsole.ai.detail.request') }}
              </h3>
              <pre :class="blockClass" data-testid="request-raw">{{ request }}</pre>
            </section>

            <section class="flex flex-col gap-3" aria-labelledby="ai-detail-response">
              <h3 id="ai-detail-response" class="text-body-lg font-bold text-foreground">
                {{ t('adminConsole.ai.detail.response') }}
              </h3>
              <p v-if="response === null" class="text-body text-muted-foreground">
                {{ t('adminConsole.ai.detail.noResponse') }}
              </p>
              <template v-else>
                <pre :class="blockClass" data-testid="response-raw">{{ response }}</pre>
                <p v-if="event.response_truncated" class="text-caption text-muted-foreground">
                  {{ t('adminConsole.ai.detail.truncated') }}
                </p>
              </template>
            </section>
          </template>
        </div>
      </QueryState>
    </DialogScrollContent>
  </Dialog>
</template>
