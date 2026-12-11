<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import AppBanner from '@/components/common/AppBanner.vue'
import { RefreshIcon, SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { cardClass } from '@/lib/ui'

defineProps<{ failed: boolean; original: boolean; busy: boolean }>()
defineEmits<{ retry: []; original: [] }>()
const { t } = useI18n()
</script>

<template>
  <div
    v-if="failed"
    role="alert"
    :class="[cardClass, 'flex flex-col items-center gap-4 px-6 py-10 text-center']"
  >
    <p class="text-body-lg text-foreground">{{ t('report.translationFailed') }}</p>
    <div class="flex flex-wrap justify-center gap-3">
      <Button :disabled="busy" @click="$emit('retry')">
        <SpinnerIcon v-if="busy" class="animate-spin" />
        {{ busy ? t('chat.translationRetrying') : t('chat.translationRetry') }}
        <RefreshIcon v-if="!busy" />
      </Button>
      <Button variant="secondary" :disabled="busy" @click="$emit('original')">{{
        t('chat.showOriginal')
      }}</Button>
    </div>
  </div>
  <AppBanner v-else-if="original" type="info">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <span>{{ t('report.showingOriginal') }}</span>
      <Button size="sm" :disabled="busy" @click="$emit('retry')">
        <SpinnerIcon v-if="busy" class="animate-spin" />
        {{ busy ? t('chat.translationRetrying') : t('chat.translationRetry') }}
        <RefreshIcon v-if="!busy" />
      </Button>
    </div>
  </AppBanner>
</template>
