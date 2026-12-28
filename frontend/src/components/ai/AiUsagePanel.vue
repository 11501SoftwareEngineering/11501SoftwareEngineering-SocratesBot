<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
/**
 * 老師首頁右邊的「AI 模型與用量」。對應 Figma「P09_Teacher_Home」（node 692:3019）右半邊：
 *   本月用量（右上「API 設定」連到 P14）、總 Token、請求次數、輸入、輸出、本月花費
 *   新活動預設模型（更換要先測試，所以連到 P14）
 * API：GET /users/me/ai/usage、GET /users/me/ai/settings
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { aiApi, aiKeys, formatUsd } from '@/api/ai'
import { SettingIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { cardClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const usage = useQuery({ queryKey: aiKeys.usage, queryFn: aiApi.usage })
const settings = useQuery({ queryKey: aiKeys.settings, queryFn: aiApi.settings })

// 後端在用量不明時回 null（不是 0），也要顯示「—」；直接呼叫 toLocaleString 會讓整張卡片渲染失敗而消失
const number = (n: number | null | undefined) => (n == null ? '—' : n.toLocaleString('en-US'))
const tiles = computed(() => {
  const u = usage.data.value
  return [
    { label: t('ai.totalTokens'), value: number(u?.total_tokens) },
    { label: t('ai.requests'), value: number(u?.request_count) },
    { label: t('ai.input'), value: number(u?.input_tokens) },
    { label: t('ai.output'), value: number(u?.output_tokens) },
  ]
})
</script>

<template>
  <section class="flex flex-col gap-2" aria-labelledby="ai-usage-title">
    <h2 id="ai-usage-title" class="text-h1-title text-foreground">{{ t('ai.panelTitle') }}</h2>
    <div :class="[cardClass, 'flex flex-col gap-3 p-6']">
      <div class="flex items-center justify-between">
        <h3 class="text-header text-foreground">{{ t('ai.thisMonth') }}</h3>
        <Button as-child variant="secondary">
          <RouterLink :to="{ name: 'TeacherAiSettings' }"
            ><SettingIcon /> {{ t('ai.apiSettings') }}</RouterLink
          >
        </Button>
      </div>
      <AppBanner v-if="settings.data.value && !settings.data.value.configured" type="info">
        {{ t('ai.noKey') }}
      </AppBanner>
      <dl class="grid grid-cols-2 gap-3">
        <div v-for="tile in tiles" :key="tile.label" class="rounded-lg bg-background px-3 py-2">
          <dt class="text-body text-muted-foreground">{{ tile.label }}</dt>
          <dd class="text-h2-title text-foreground">{{ tile.value }}</dd>
        </div>
        <div class="col-span-2 rounded-lg bg-background px-3 py-2">
          <dt class="text-body text-muted-foreground">{{ t('ai.cost') }}</dt>
          <dd class="text-h2-title text-foreground">{{ formatUsd(usage.data.value?.cost_usd) }}</dd>
        </div>
      </dl>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="min-w-0">
          <p class="text-body text-muted-foreground">{{ t('ai.defaultModel') }}</p>
          <p class="text-body-lg text-foreground [overflow-wrap:anywhere]">
            {{ settings.data.value?.default_model?.name ?? '—' }}
          </p>
        </div>
        <RouterLink
          :to="{ name: 'TeacherAiSettings' }"
          class="touch-target rounded text-body text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >{{ t('ai.changeModel') }}</RouterLink
        >
      </div>
    </div>
  </section>
</template>
