<script setup lang="ts">
/**
 * 摘要的版本選單：發布過的每一版（由新到舊），有還沒發布的草稿時多一項「草稿」（值是 DRAFT）。
 * 只有一項時沒有東西可以切換，直接顯示文字。
 */
import { computed } from 'vue'
import AppSelect from '@/components/form/AppSelect.vue'
import { DRAFT } from './version'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const props = defineProps<{
  versions: number[]
  /** 學生目前看到的版本 */
  live: number | null
  hasDraft: boolean
}>()
const value = defineModel<number>({ required: true })

const options = computed(() => [
  ...(props.hasDraft ? [{ value: DRAFT, label: t('perspective.versionStatus.draft') }] : []),
  ...props.versions.map((version) => {
    const v = String(version).padStart(2, '0')
    return {
      value: version,
      label: version === props.live ? t('perspective.liveVersion', { v }) : `Ver. ${v}`,
    }
  }),
])
</script>

<template>
  <AppSelect
    v-if="options.length > 1"
    v-model="value"
    size="sm"
    class="min-w-[160px]"
    :label="t('perspective.version')"
    :options="options"
  />
  <span v-else-if="versions.length">{{ options[0]?.label }}</span>
</template>
