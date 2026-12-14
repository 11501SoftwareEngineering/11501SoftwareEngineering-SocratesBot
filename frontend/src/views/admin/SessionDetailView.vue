<script setup lang="ts">
/**
 * 管理員：一段學生對話的完整紀錄（從 AI 事件列表的「查看對話」進來）。
 *   上方：學生、課程、活動、狀態、開始／結束時間
 *   左邊：對話內容（AI 和學生依序排列）
 *   右邊：查詢小幫手的問答、這段對話的每次 AI 呼叫（點「詳細」看送給 AI 的內容和回應）
 * API：GET /admin/sessions/{id}、GET /admin/ai/events/{id}（詳細）
 */
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useRoute } from 'vue-router'
import { USAGE_STAGES } from '@/api/ai'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import AiEventDetailDialog from '@/components/admin/AiEventDetailDialog.vue'
import CountBadge from '@/components/common/CountBadge.vue'
import QueryState from '@/components/common/QueryState.vue'
import { Button } from '@/components/ui/button'
import { cardClass } from '@/lib/ui'
import { cn, formatDateTime } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()
const sessionId = computed(() => String(route.params.sessionId))

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => adminConsoleKeys.session(sessionId.value)),
  queryFn: () => adminConsoleApi.getSession(sessionId.value),
})

const breadcrumbs = computed(() => [
  { label: t('routes.adminAi'), to: { name: 'AdminAi', query: { tab: 'events' } } },
])

const facts = computed(() => {
  const s = data.value
  if (!s) return []
  return [
    {
      key: 'student',
      label: t('adminConsole.session.student'),
      value: `${s.student.account_id}（${s.student.name}）`,
    },
    { key: 'course', label: t('adminConsole.session.course'), value: s.course.name },
    { key: 'status', label: t('adminConsole.session.status'), value: s.status },
    {
      key: 'goal',
      label: t('adminConsole.session.goalReached'),
      value: s.goal_reached ? t('adminConsole.session.yes') : t('adminConsole.session.no'),
    },
    {
      key: 'started',
      label: t('adminConsole.session.started'),
      value: formatDateTime(s.started_at),
    },
    {
      key: 'ended',
      label: t('adminConsole.session.ended'),
      value: formatDateTime(s.ended_at ?? s.completed_at) || '—',
    },
  ]
})

const senderLabel = (sender: string) =>
  sender === 'student' || sender === 'ai' ? t(`adminConsole.session.sender.${sender}`) : sender
const stageLabel = (value: string) => USAGE_STAGES.find((s) => s.value === value)?.label ?? value

const detailId = ref<string | null>(null)
</script>

<template>
  <div>
    <QueryState
      :loading="isPending"
      :error="error"
      :error-text="t('adminConsole.session.loadError')"
      @retry="refetch()"
    >
      <template v-if="data">
        <AdminPageTitle :breadcrumbs="breadcrumbs" :title="data.topic.title" />
        <dl class="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-body-lg text-muted-foreground">
          <div v-for="fact in facts" :key="fact.key" class="flex gap-2">
            <dt>{{ fact.label }}</dt>
            <dd class="text-foreground" :data-testid="`session-${fact.key}`">{{ fact.value }}</dd>
          </div>
        </dl>

        <div class="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <section
            :class="[cardClass, 'flex flex-col gap-4 p-[30px]']"
            aria-labelledby="session-messages-title"
          >
            <div class="flex items-center gap-2">
              <h2 id="session-messages-title" class="text-h2-title text-foreground">
                {{ t('adminConsole.session.conversation') }}
              </h2>
              <CountBadge :count="data.messages.length" />
            </div>
            <p v-if="data.messages.length === 0" class="text-body-lg text-muted-foreground">
              {{ t('adminConsole.session.noMessages') }}
            </p>
            <ol v-else class="flex flex-col gap-3">
              <li
                v-for="message in data.messages"
                :key="message.id"
                :class="
                  cn(
                    'flex max-w-[85%] flex-col gap-1 rounded-lg px-4 py-3',
                    message.sender === 'student'
                      ? 'self-end bg-primary-light/40'
                      : 'self-start bg-background',
                  )
                "
                data-testid="session-message"
              >
                <span class="text-caption text-muted-foreground">
                  {{ senderLabel(message.sender) }} · {{ formatDateTime(message.created_at) }}
                </span>
                <p class="whitespace-pre-wrap break-words text-body text-foreground">
                  {{ message.content }}
                </p>
              </li>
            </ol>
          </section>

          <div class="flex flex-col gap-6">
            <section
              :class="[cardClass, 'flex flex-col gap-4 p-[30px]']"
              aria-labelledby="session-lookups-title"
            >
              <div class="flex items-center gap-2">
                <h2 id="session-lookups-title" class="text-h2-title text-foreground">
                  {{ t('adminConsole.session.lookups') }}
                </h2>
                <CountBadge :count="data.lookups.length" />
              </div>
              <p v-if="data.lookups.length === 0" class="text-body text-muted-foreground">
                {{ t('adminConsole.session.noLookups') }}
              </p>
              <ol v-else class="flex flex-col gap-3">
                <li
                  v-for="lookup in data.lookups"
                  :key="lookup.id"
                  class="flex flex-col gap-1 rounded-lg bg-background px-4 py-3"
                  data-testid="session-lookup"
                >
                  <span class="text-caption text-muted-foreground">
                    {{ senderLabel(lookup.sender) }} · {{ formatDateTime(lookup.created_at) }}
                  </span>
                  <blockquote
                    v-if="lookup.quote"
                    class="border-l-2 border-border pl-2 text-caption text-muted-foreground"
                  >
                    {{ t('adminConsole.session.quote', { text: lookup.quote }) }}
                  </blockquote>
                  <p class="whitespace-pre-wrap break-words text-body text-foreground">
                    {{ lookup.content }}
                  </p>
                </li>
              </ol>
            </section>

            <section
              :class="[cardClass, 'flex flex-col gap-4 p-[30px]']"
              aria-labelledby="session-ai-title"
            >
              <div class="flex items-center gap-2">
                <h2 id="session-ai-title" class="text-h2-title text-foreground">
                  {{ t('adminConsole.session.aiCalls') }}
                </h2>
                <CountBadge :count="data.ai_events.length" />
              </div>
              <p v-if="data.ai_events.length === 0" class="text-body text-muted-foreground">
                {{ t('adminConsole.session.noAiCalls') }}
              </p>
              <ol v-else class="flex flex-col divide-y divide-border">
                <li
                  v-for="event in data.ai_events"
                  :key="event.id"
                  class="flex items-center justify-between gap-3 py-2"
                  data-testid="session-ai-event"
                >
                  <div class="flex min-w-0 flex-col">
                    <span class="text-body text-foreground">
                      {{ stageLabel(event.stage) }}（{{ event.task }}）
                    </span>
                    <span class="text-caption text-muted-foreground">
                      {{ formatDateTime(event.started_at) }} ·
                      {{ t(`adminConsole.ai.status.${event.status}`) }}
                    </span>
                  </div>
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
                </li>
              </ol>
            </section>
          </div>
        </div>

        <AiEventDetailDialog v-model:event-id="detailId" hide-conversation-link />
      </template>
    </QueryState>
  </div>
</template>
