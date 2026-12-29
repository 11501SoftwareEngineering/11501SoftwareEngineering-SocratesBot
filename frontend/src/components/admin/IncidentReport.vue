<script setup lang="ts">
import { computed } from 'vue'
import type { IncidentDone } from '@/api/adminConsole'
import CopyButton from '@/components/common/CopyButton.vue'
import { ExternalIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { grafanaDashboardUrl } from '@/lib/grafana'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ incident: IncidentDone }>()

const { t } = useI18n()

const fileName = computed(() => `incident-${props.incident.id}.json`)
const pathPlaceholder = computed(() => `<${t('adminConsole.incidents.reproPath')}>`)
const command = computed(
  () => `make -C backend repro INCIDENT="${pathPlaceholder.value}" BASE_URL=http://localhost:8000`,
)
const reportUrl = computed(() =>
  grafanaDashboardUrl('incident-analysis', { trace_id: props.incident.trace_id }),
)

function download() {
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(props.incident, null, 2)], { type: 'application/json' }),
  )
  const link = document.createElement('a')
  link.href = url
  link.download = fileName.value
  link.click()
  URL.revokeObjectURL(url)
}
</script>

<template>
  <dl class="grid gap-4 text-body sm:grid-cols-[auto_1fr]">
    <dt class="font-bold">{{ t('adminConsole.incidents.category') }}</dt>
    <dd>
      {{ t(`adminConsole.incidents.modes.${incident.triage.mode}`) }} ·
      {{ incident.analysis.category }}
    </dd>
    <dt class="font-bold">{{ t('adminConsole.incidents.rootCause') }}</dt>
    <dd data-testid="incident-root-cause">{{ incident.analysis.root_cause }}</dd>
    <dt class="font-bold">{{ t('adminConsole.incidents.location') }}</dt>
    <dd class="font-mono">
      {{ incident.analysis.location.file }}:{{ incident.analysis.location.line }}
      {{ incident.analysis.location.function }}
    </dd>
    <dt class="font-bold">{{ t('adminConsole.incidents.fix') }}</dt>
    <dd>{{ incident.analysis.fix }}</dd>
  </dl>

  <div class="flex flex-wrap items-center gap-3">
    <Button variant="secondary" type="button" @click="download">
      {{ t('adminConsole.incidents.download') }}
    </Button>
    <a
      v-if="reportUrl"
      :href="reportUrl"
      target="_blank"
      rel="noopener"
      class="flex items-center gap-2 text-header text-muted-foreground underline underline-offset-4 hover:text-foreground"
      data-testid="incident-grafana-report"
    >
      {{ t('adminConsole.incidents.openReport') }}
      <ExternalIcon aria-hidden="true" class="size-4" />
      <span class="sr-only">{{ t('adminConsole.opensInNewTab') }}</span>
    </a>
  </div>

  <div class="flex flex-col gap-2">
    <h3 class="text-header font-bold">{{ t('adminConsole.incidents.repro') }}</h3>
    <p class="text-body text-muted-foreground">
      {{ t('adminConsole.incidents.reproHint', { path: pathPlaceholder }) }}
    </p>
    <div class="flex items-start gap-2">
      <pre
        class="min-w-0 flex-1 overflow-x-auto rounded-lg bg-background px-4 py-3 font-mono text-body"
        data-testid="incident-command"
        >{{ command }}</pre>
      <CopyButton
        :text="command"
        :label="t('adminConsole.incidents.copyCommand')"
        :done-label="t('adminConsole.incidents.commandCopied')"
      />
    </div>
  </div>
</template>
