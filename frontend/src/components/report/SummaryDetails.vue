<script setup lang="ts">
import { useI18n } from 'vue-i18n'
import { cardClass } from '@/lib/ui'
import type { PublishedSummary } from '@/api/summaries'

defineProps<{ summary: Pick<PublishedSummary, 'discussion_questions' | 'limitations'> }>()
const { t } = useI18n()
</script>

<template>
  <section
    v-for="section in [
      { title: t('report.openQuestions'), items: summary.discussion_questions },
      { title: t('report.summaryLimitations'), items: summary.limitations },
    ].filter((item) => item.items?.length)"
    :key="section.title"
    :class="[cardClass, 'space-y-2 p-5']"
  >
    <h2 class="font-heading text-h2-title text-foreground">{{ section.title }}</h2>
    <ul class="list-disc space-y-2 pl-5 text-body-lg text-muted-foreground">
      <li v-for="(item, i) in section.items" :key="i">{{ item }}</li>
    </ul>
  </section>
</template>
