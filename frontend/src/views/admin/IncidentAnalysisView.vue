<script setup lang="ts">
import { computed } from 'vue'
import axios from 'axios'
import { useQuery } from '@tanstack/vue-query'
import {
  ACTIVE_INCIDENT_STATUSES,
  adminConsoleApi,
  adminConsoleKeys,
  type IncidentStatus,
} from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import IncidentReport from '@/components/admin/IncidentReport.vue'
import IncidentStartForm from '@/components/admin/IncidentStartForm.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { useRouteQuery } from '@/composables/useRouteQuery'
import { cardClass } from '@/lib/ui'
import { formatDateTime, getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const query = useRouteQuery()

const POLL_MS = 2000
const STATUS_TONE: Record<IncidentStatus, 'primary' | 'secondary' | 'accent'> = {
  queued: 'secondary',
  collecting: 'secondary',
  analyzing: 'secondary',
  done: 'primary',
  failed: 'accent',
}

const traceFromLink = query.text('trace_id')
const analysisId = query.text('id')

const { data: incident, error } = useQuery({
  queryKey: computed(() => adminConsoleKeys.incidentAnalysis(analysisId.value)),
  queryFn: () => adminConsoleApi.getIncidentAnalysis(analysisId.value),
  enabled: computed(() => !!analysisId.value),
  refetchInterval: ({ state }) => {
    const active = !state.data || ACTIVE_INCIDENT_STATUSES.includes(state.data.status)
    return active && !state.error ? POLL_MS : false
  },
})
const expired = computed(
  () => axios.isAxiosError(error.value) && error.value.response?.status === 404,
)
</script>

<template>
  <div class="flex flex-col gap-6">
    <AdminPageTitle :title="t('adminConsole.incidents.title')" />

    <IncidentStartForm
      :linked-trace-id="traceFromLink"
      @started="(started) => query.patch({ id: started.id, trace_id: started.trace_id })"
    />

    <section
      v-if="analysisId"
      :class="[cardClass, 'flex flex-col gap-4 p-[30px]']"
      aria-live="polite"
      data-testid="incident-analysis"
    >
      <p v-if="expired" class="text-body text-muted-foreground">
        {{ t('adminConsole.incidents.expired') }}
      </p>
      <p v-else-if="error" class="text-body text-destructive" role="alert">
        {{ getApiErrorMessage(error, t('adminConsole.incidents.loadFailed')) }}
      </p>
      <template v-else-if="incident">
        <div class="flex flex-wrap items-center gap-3">
          <StatusTag :tone="STATUS_TONE[incident.status]" data-testid="incident-status">
            {{ t(`adminConsole.incidents.status.${incident.status}`) }}
          </StatusTag>
          <span v-if="incident.evidence" class="text-header text-foreground">
            {{ incident.evidence.trigger.method }} {{ incident.evidence.trigger.route }} →
            {{ incident.evidence.trigger.status_code ?? '?' }}
          </span>
          <span class="text-body text-muted-foreground">
            {{ incident.trace_id }} · {{ formatDateTime(incident.created_at) }}
          </span>
        </div>

        <p v-if="incident.error" class="text-body text-destructive" role="alert">
          {{ incident.error }}
        </p>

        <IncidentReport v-if="incident.status === 'done'" :incident="incident" />
      </template>
    </section>
  </div>
</template>
