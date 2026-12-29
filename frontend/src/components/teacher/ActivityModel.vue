<script setup lang="ts">
/**
 * 活動使用的模型。建立活動時就決定了，之後改老師的預設模型不會影響它。
 * 建議清單裡的模型顯示名稱，其他的顯示 OpenRouter ID。
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { topicKeys, topicsApi } from '@/api/topics'
import { useI18n } from 'vue-i18n'

const props = defineProps<{ modelId: string | null | undefined }>()
const { t } = useI18n()
const models = useQuery({ queryKey: topicKeys.models, queryFn: topicsApi.models })
const name = computed(() => {
  // 舊活動沒有記錄模型時，後端用系統的預設模型
  if (!props.modelId) return t('activity.modelSystem')
  return models.data.value?.find((m) => m.model_id === props.modelId)?.name ?? props.modelId
})
</script>

<template>
  <!-- 等清單讀完（或失敗）再顯示，才不會先閃過 ID 再變成名稱 -->
  <p
    v-if="!models.isPending.value"
    class="text-body text-muted-foreground [overflow-wrap:anywhere]"
  >
    {{ t('activity.model', { name }) }}
  </p>
</template>
