<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useMutation } from '@tanstack/vue-query'
import { adminConsoleApi, type IncidentAnalysis } from '@/api/adminConsole'
import FormField from '@/components/common/FormField.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cardClass } from '@/lib/ui'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ linkedTraceId: string }>()
const emit = defineEmits<{ started: [incident: IncidentAnalysis] }>()

const { t } = useI18n()

const TRACE_ID = /^[0-9a-f]{32}$/

const traceId = ref(props.linkedTraceId)
watch(
  () => props.linkedTraceId,
  (value) => {
    if (value) traceId.value = value
  },
)
const normalized = computed(() => traceId.value.trim().toLowerCase())
const valid = computed(() => TRACE_ID.test(normalized.value))
const traceError = computed(() =>
  traceId.value && !valid.value ? t('adminConsole.incidents.traceIdInvalid') : '',
)

const start = useMutation({
  mutationFn: () => adminConsoleApi.startIncidentAnalysis(normalized.value),
  onSuccess: (incident) => emit('started', incident),
})
</script>

<template>
  <section :class="[cardClass, 'flex flex-col gap-4 p-[30px]']">
    <p class="text-body text-muted-foreground">{{ t('adminConsole.incidents.intro') }}</p>
    <form class="flex flex-col gap-4" novalidate @submit.prevent="valid && start.mutate()">
      <FormField
        :label="t('adminConsole.incidents.traceId')"
        :hint="t('adminConsole.incidents.traceIdHint')"
        :error="traceError"
      >
        <template #default="field">
          <Input
            v-model="traceId"
            v-bind="field"
            :id="field.id"
            autocomplete="off"
            spellcheck="false"
            data-testid="incident-trace-id"
          />
        </template>
      </FormField>
      <p v-if="start.error.value" class="text-body text-destructive" role="alert">
        {{ getApiErrorMessage(start.error.value, t('adminConsole.incidents.startFailed')) }}
      </p>
      <div>
        <Button type="submit" :disabled="!valid || start.isPending.value">
          {{ t('adminConsole.incidents.start') }}
        </Button>
      </div>
    </form>
  </section>
</template>
