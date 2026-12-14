<script setup lang="ts">
/**
 * 管理員：一次 AI 呼叫的詳細內容（事件列表、對話紀錄頁共用）。
 *   上方：時間、老師、課程、活動、階段／任務、模型、Key、狀態、耗時；學生端的呼叫可以連到對話紀錄
 *   送給 AI 的內容：messages 依角色分段（系統指示、輸入、AI），其他參數（model、max_tokens…）收在下面
 *   AI 回應：先顯示回覆內容（choices[0].message.content），完整回應收在「完整回應」裡
 *   原始內容只保留 retention_days 天，過期後顯示提示；金鑰一律已遮蔽
 * eventId 有值就打開；關掉時設回 null。
 * API：GET /admin/ai/events/{id}
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink } from 'vue-router'
import { formatUsd, USAGE_STAGES } from '@/api/ai'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import QueryState from '@/components/common/QueryState.vue'
import { Dialog, DialogScrollContent, DialogTitle } from '@/components/ui/dialog'
import { tableLinkClass } from '@/lib/ui'
import { formatDateTime } from '@/lib/utils'
import { useI18n } from 'vue-i18n'
import { errorReasonLabel, formatCount, formatLatency } from './aiFormat'

const eventId = defineModel<string | null>('eventId', { default: null })
/** 已經在對話紀錄頁時不再顯示「查看對話」 */
const props = defineProps<{ hideConversationLink?: boolean }>()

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

const ROLES = ['system', 'developer', 'user', 'assistant'] as const
const roleLabel = (role: unknown) =>
  typeof role === 'string' && (ROLES as readonly string[]).includes(role)
    ? t(`adminConsole.ai.detail.roles.${role}`)
    : String(role)

const pretty = (value: unknown) =>
  typeof value === 'string' ? value : JSON.stringify(value, null, 2)

/** messages 的 content 可能是字串或多段內容（[{type:'text', text}]） */
function contentText(content: unknown): string {
  if (typeof content === 'string') return content
  if (Array.isArray(content)) {
    return content
      .map((part) =>
        part && typeof part === 'object' && 'text' in part ? String(part.text) : pretty(part),
      )
      .join('\n')
  }
  return pretty(content)
}

const messages = computed(() => {
  const list = event.value?.request_json?.messages
  if (!Array.isArray(list)) return []
  return list.map((message, index) => ({
    key: index,
    role: roleLabel(message?.role),
    text: contentText(message?.content),
  }))
})

/** messages 以外的參數（model、max_tokens、response_format…） */
const requestOptions = computed(() => {
  const request = event.value?.request_json
  if (!request) return null
  const rest = Object.fromEntries(Object.entries(request).filter(([key]) => key !== 'messages'))
  return Object.keys(rest).length ? pretty(rest) : null
})

/** 回應是 JSON 就排版，並把回覆內容拿出來；不是 JSON 就原樣顯示 */
const response = computed(() => {
  const text = event.value?.response_text
  if (text == null) return null
  try {
    const body = JSON.parse(text)
    const reply = body?.choices?.[0]?.message?.content
    return { reply: typeof reply === 'string' ? reply : null, raw: pretty(body) }
  } catch {
    return { reply: null, raw: text }
  }
})

const stageLabel = (value: string) => USAGE_STAGES.find((s) => s.value === value)?.label ?? value

const facts = computed(() => {
  const e = event.value
  if (!e) return []
  const ownKey = e.credential_source === 'teacher'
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
      key: 'keySource',
      label: t('adminConsole.ai.columns.keySource'),
      value: t(`adminConsole.ai.keySource.${e.credential_source}`),
    },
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
      value: ownKey ? t('adminConsole.ai.ownKeyCostHidden') : formatCount(e.total_tokens),
    },
    {
      key: 'cost',
      label: t('adminConsole.ai.columns.cost'),
      value: ownKey ? t('adminConsole.ai.ownKeyCostHidden') : formatUsd(e.cost_usd, 4),
    },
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
          <RouterLink
            v-if="event.session_id && !props.hideConversationLink"
            :to="{ name: 'AdminSession', params: { sessionId: event.session_id } }"
            :class="[tableLinkClass, 'self-start text-body']"
            data-testid="detail-conversation-link"
          >
            {{ t('adminConsole.ai.viewConversation') }}
          </RouterLink>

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
              <div
                v-for="message in messages"
                :key="message.key"
                class="flex flex-col gap-1"
                data-testid="request-message"
              >
                <span class="text-body font-bold text-muted-foreground">{{ message.role }}</span>
                <pre :class="blockClass">{{ message.text }}</pre>
              </div>
              <details v-if="requestOptions">
                <summary class="cursor-pointer text-body text-muted-foreground">
                  {{ t('adminConsole.ai.detail.requestOptions') }}
                </summary>
                <pre :class="[blockClass, 'mt-2']">{{ requestOptions }}</pre>
              </details>
            </section>

            <section class="flex flex-col gap-3" aria-labelledby="ai-detail-response">
              <h3 id="ai-detail-response" class="text-body-lg font-bold text-foreground">
                {{ t('adminConsole.ai.detail.response') }}
              </h3>
              <p v-if="response === null" class="text-body text-muted-foreground">
                {{ t('adminConsole.ai.detail.noResponse') }}
              </p>
              <template v-else>
                <div v-if="response.reply !== null" class="flex flex-col gap-1">
                  <span class="text-body font-bold text-muted-foreground">
                    {{ t('adminConsole.ai.detail.reply') }}
                  </span>
                  <pre :class="blockClass" data-testid="response-reply">{{ response.reply }}</pre>
                </div>
                <details :open="response.reply === null">
                  <summary class="cursor-pointer text-body text-muted-foreground">
                    {{ t('adminConsole.ai.detail.rawResponse') }}
                  </summary>
                  <pre :class="[blockClass, 'mt-2']" data-testid="response-raw">{{
                    response.raw
                  }}</pre>
                </details>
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
