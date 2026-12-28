<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
/**
 * 老師：AI 用量與金鑰。對應 Figma「P14_Teacher_AI」（node 750:2506）、「P14_NoKey」（1022:3121）、
 * 「P14_RemoveKey」（750:2599）。
 *   本月用量：月份、更新時間、「更新」；總 Token／輸入／輸出／請求次數／本月花費；各階段用量；新活動預設模型
 *   API key：最多 10 把，由上往下依序使用；新增、拖曳調整順序、移除（先確認）
 *   模型價格（#model-prices，老師首頁的「查看模型價格」會連到這裡；捲動在 router 的 scrollBehavior）
 * API：GET /users/me/ai/usage、GET /users/me/ai/settings、POST /users/me/ai/api-keys、
 *      PUT /users/me/ai/api-keys/order、DELETE /users/me/ai/api-keys/{id}、
 *      PATCH /users/me/ai/model、GET /inquiry-models
 */
import { computed, nextTick, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { GripVertical } from '@lucide/vue'
import { aiApi, aiKeys, formatUsd, USAGE_STAGES, type ApiKey } from '@/api/ai'
import { courseKeys } from '@/api/courses'
import { topicKeys, topicsApi } from '@/api/topics'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PageTitle from '@/components/common/PageTitle.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import AppSelect from '@/components/form/AppSelect.vue'
import { RefreshIcon, SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDragOrder } from '@/composables/useDragOrder'
import { getApiErrorMessage } from '@/lib/utils'
import { cardClass, pageClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const queryClient = useQueryClient()
const usage = useQuery({ queryKey: aiKeys.usage, queryFn: aiApi.usage })
const settings = useQuery({ queryKey: aiKeys.settings, queryFn: aiApi.settings })
const models = useQuery({ queryKey: topicKeys.models, queryFn: topicsApi.models })
/** 下拉選單的選項（模型 id → 名稱） */
const modelOptions = computed(() =>
  (models.data.value ?? []).map((m) => ({ value: m.model_id, label: m.name })),
)

const num = (n: number | null | undefined) => (n == null ? '—' : n.toLocaleString('en-US'))
const hasUsage = computed(() => !!usage.data.value?.request_count)
const month = computed(() => {
  const [y, m] = (usage.data.value?.month ?? '').split('-')
  return y && m ? t('ai.month', { y, m: Number(m) }) : ''
})
const updatedAt = computed(() => {
  const at = usage.data.value?.updated_at
  if (!at) return t('ai.noData')
  const d = new Date(at)
  const pad = (n: number) => String(n).padStart(2, '0')
  return t('ai.updatedAt', {
    time: `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`,
  })
})
const tiles = computed(() => {
  const u = hasUsage.value ? usage.data.value : undefined
  return [
    { label: t('ai.totalTokens'), value: num(u?.total_tokens) },
    { label: t('ai.input'), value: num(u?.input_tokens) },
    { label: t('ai.output'), value: num(u?.output_tokens) },
    { label: t('ai.requests'), value: num(u?.request_count) },
    { label: t('ai.cost'), value: formatUsd(u?.cost_usd) },
  ]
})
const stages = computed(() =>
  USAGE_STAGES.map(({ value, label }) => {
    const s = usage.data.value?.by_stage.find((x) => x.stage === value)
    const used = !!s?.request_count
    return {
      label,
      input: used ? num(s?.input_tokens) : '—',
      output: used ? num(s?.output_tokens) : '—',
      count: used ? num(s?.request_count) : '—',
    }
  }),
)

// 預設模型
const modelError = ref('')
const setModel = useMutation({
  mutationFn: (modelId: string) => aiApi.setDefaultModel(modelId),
  onSuccess: () => {
    modelError.value = ''
    void queryClient.invalidateQueries({ queryKey: aiKeys.settings })
  },
  onError: (err) => (modelError.value = getApiErrorMessage(err, t('errors.saveFailed'))),
})
const defaultModelId = computed(() => settings.data.value?.default_model?.id ?? '')

// API key
const MAX_KEYS = 10
// 放開後先照新順序顯示，等重新讀取完再以後端為準，畫面才不會跳回舊順序
const newOrder = ref<string[]>()
const apiKeys = computed(() => {
  const keys = settings.data.value?.api_keys ?? []
  const order = newOrder.value
  return order ? [...keys].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id)) : keys
})
const newKey = ref('')
const keyError = ref('')
const keyNotice = ref('')
const saveKey = useMutation({
  mutationFn: () => aiApi.addApiKey(newKey.value.trim()),
  onSuccess: () => {
    newKey.value = ''
    keyError.value = ''
    keyNotice.value = t('ai.keySaved')
    void queryClient.invalidateQueries({ queryKey: aiKeys.settings })
    // 課程的 ai_key_configured 跟著變
    void queryClient.invalidateQueries({ queryKey: courseKeys.all })
  },
  onError: (err) => {
    keyNotice.value = ''
    const status = isAxiosError(err) ? err.response?.status : undefined
    keyError.value =
      status === 400 || status === 422
        ? t('ai.keyFormat')
        : getApiErrorMessage(err, t('errors.saveFailed'))
  },
})
const orderKeys = useMutation({
  mutationFn: aiApi.orderApiKeys,
  onSuccess: () => {
    keyError.value = ''
    keyNotice.value = t('ai.keyOrderSaved')
  },
  onError: (err) => {
    keyNotice.value = ''
    keyError.value = getApiErrorMessage(err, t('errors.saveFailed'))
  },
  // 失敗（例如另一個分頁改過）也要重新讀取；等讀完才能再按，避免用舊的順序送出
  onSettled: async () => {
    await queryClient.invalidateQueries({ queryKey: aiKeys.settings })
    newOrder.value = undefined
  },
})
const { dragging, start, move, rowStyle } = useDragOrder({
  ids: computed(() => apiKeys.value.map((key) => key.id)),
  disabled: orderKeys.isPending,
  onReorder: (ids) => {
    newOrder.value = ids
    orderKeys.mutate(ids)
  },
})
async function moveByKeyboard(event: KeyboardEvent, index: number, step: -1 | 1) {
  const handle = event.currentTarget as HTMLElement
  if (!move(index, index + step)) return
  // 這一列在 DOM 裡搬了位置，焦點要跟著它
  await nextTick()
  handle.focus()
}
const removeOpen = ref(false)
const removing = ref<ApiKey>()
function askRemove(key: ApiKey) {
  removing.value = key
  removeOpen.value = true
}
const removeKey = useMutation({
  mutationFn: (id: string) => aiApi.removeApiKey(id),
  onSuccess: () => {
    removeOpen.value = false
    keyError.value = ''
    keyNotice.value = t('ai.keyRemoved')
    void queryClient.invalidateQueries({ queryKey: aiKeys.settings })
    // 課程的 ai_key_configured 跟著變
    void queryClient.invalidateQueries({ queryKey: courseKeys.all })
  },
  onError: (err) => {
    removeOpen.value = false
    keyNotice.value = ''
    keyError.value = getApiErrorMessage(err, t('ai.removeFailed'))
  },
})
watch(newKey, () => (keyError.value = ''))
function submitKey() {
  if (!newKey.value.trim()) {
    keyError.value = t('ai.keyRequired')
    return
  }
  saveKey.mutate()
}
</script>

<template>
  <div :class="pageClass">
    <PageTitle
      :title="t('ai.title')"
      :breadcrumbs="[{ label: t('common.myCourses'), to: { name: 'TeacherCourses' } }]"
    />

    <!-- 本月用量 -->
    <section
      :class="[cardClass, 'mt-[23px] flex flex-col gap-4 p-5 sm:p-[30px]']"
      aria-labelledby="usage-title"
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <h2 id="usage-title" class="flex items-baseline gap-3 text-h2-title text-foreground">
          {{ t('ai.thisMonth') }} <span class="text-body text-muted-foreground">{{ month }}</span>
        </h2>
        <div class="flex items-center gap-3">
          <span class="text-body text-muted-foreground">{{ updatedAt }}</span>
          <Button variant="secondary" :disabled="usage.isFetching.value" @click="usage.refetch()">
            <SpinnerIcon v-if="usage.isFetching.value" class="animate-spin" />
            <RefreshIcon v-else />
            {{ t('ai.refresh') }}
          </Button>
        </div>
      </div>
      <AppBanner v-if="usage.error.value" type="error">
        {{ getApiErrorMessage(usage.error.value, t('ai.usageError')) }}
      </AppBanner>
      <dl class="grid grid-cols-2 gap-4 sm:grid-cols-5">
        <div v-for="t in tiles" :key="t.label" class="rounded-lg bg-background px-4 py-3">
          <dt class="text-body text-muted-foreground">{{ t.label }}</dt>
          <dd class="text-h2-title text-foreground">{{ t.value }}</dd>
        </div>
      </dl>

      <h3 class="text-body-lg font-medium text-foreground">{{ t('ai.byStage') }}</h3>
      <table class="w-full text-left text-body text-foreground [overflow-wrap:anywhere]">
        <thead class="text-muted-foreground">
          <tr>
            <th scope="col" class="w-1/4 py-1 font-normal">{{ t('ai.stage') }}</th>
            <th scope="col" class="w-1/4 py-1 font-normal">{{ t('ai.input') }}</th>
            <th scope="col" class="w-1/4 py-1 font-normal">{{ t('ai.output') }}</th>
            <th scope="col" class="w-1/4 py-1 font-normal">{{ t('ai.count') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in stages" :key="s.label">
            <th scope="row" class="py-1 font-normal">{{ s.label }}</th>
            <td class="py-1">{{ s.input }}</td>
            <td class="py-1">{{ s.output }}</td>
            <td class="py-1">{{ s.count }}</td>
          </tr>
        </tbody>
      </table>

      <div class="flex flex-wrap items-end gap-4">
        <AppSelect
          class="w-full max-w-[420px]"
          :label="t('ai.defaultModel')"
          :options="modelOptions"
          :placeholder="t('ai.selectModel')"
          :model-value="defaultModelId"
          :disabled="setModel.isPending.value"
          :error="modelError"
          @update:model-value="(id: string) => setModel.mutate(id)"
        />
        <a
          href="#model-prices"
          class="touch-target mb-2 rounded text-body text-muted-foreground outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >{{ t('ai.scrollToPrices') }}</a
        >
      </div>
    </section>

    <!-- API key -->
    <section
      :class="[cardClass, 'mt-6 flex flex-col gap-4 p-5 sm:p-[30px]']"
      aria-labelledby="key-title"
    >
      <h2 id="key-title" class="text-h2-title text-foreground">API key</h2>
      <p
        v-if="settings.data.value"
        class="flex flex-wrap items-center gap-3 text-body text-foreground"
      >
        <template v-if="settings.data.value.configured">
          <StatusTag>{{ t('ai.configured') }}</StatusTag>
          <span>{{ t('ai.keyOrderHint') }}</span>
          <span v-if="apiKeys.length > 1">{{ t('ai.keyDragHint') }}</span>
        </template>
        <template v-else>
          <StatusTag tone="secondary">{{ t('ai.notConfigured') }}</StatusTag>
          <span>{{ t('ai.needKey') }}</span>
        </template>
      </p>
      <ol v-if="apiKeys.length" class="flex flex-col gap-2">
        <li
          v-for="(key, index) in apiKeys"
          :key="key.id"
          class="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-lg bg-background px-4 py-3 text-body text-foreground"
          :class="{
            'cursor-grab select-none': apiKeys.length > 1 && dragging === undefined,
            'relative z-10 cursor-grabbing select-none shadow-elevated': dragging === index,
            'select-none transition-transform motion-reduce:transition-none':
              dragging !== undefined && dragging !== index,
          }"
          :style="rowStyle(index)"
          @pointerdown="start($event, index)"
        >
          <Button
            v-if="apiKeys.length > 1"
            type="button"
            variant="ghost"
            size="icon"
            data-drag-handle
            class="-ml-2 cursor-[inherit] touch-none"
            :aria-label="t('ai.keyMove', { key: key.masked_key })"
            @keydown.up.prevent="moveByKeyboard($event, index, -1)"
            @keydown.down.prevent="moveByKeyboard($event, index, 1)"
            ><GripVertical aria-hidden="true"
          /></Button>
          <span class="min-w-0 flex-1 [overflow-wrap:anywhere]">{{ key.masked_key }}</span>
          <div class="flex items-center gap-1">
            <Button
              type="button"
              variant="destructive"
              :aria-label="t('ai.keyRemoveNamed', { key: key.masked_key })"
              :disabled="removeKey.isPending.value"
              @click="askRemove(key)"
              >{{ t('common.remove') }}</Button
            >
          </div>
        </li>
      </ol>
      <form class="flex flex-col gap-3" @submit.prevent="submitKey">
        <label for="api-key" class="sr-only">
          {{ settings.data.value?.configured ? t('ai.newKey') : t('ai.openRouterKey') }}
        </label>
        <Input
          id="api-key"
          v-model="newKey"
          type="password"
          autocomplete="off"
          class="h-12 text-body-lg"
          :placeholder="settings.data.value?.configured ? t('ai.newKey') : t('ai.openRouterKey')"
          :aria-invalid="!!keyError"
          :aria-describedby="keyError ? 'api-key-error' : undefined"
        />
        <p v-if="keyError" id="api-key-error" role="alert" class="text-body text-destructive">
          {{ keyError }}
        </p>
        <AppBanner v-else-if="keyNotice" type="success">{{ keyNotice }}</AppBanner>
        <div class="flex justify-end gap-3">
          <Button type="submit" :disabled="saveKey.isPending.value || apiKeys.length >= MAX_KEYS">
            {{ saveKey.isPending.value ? t('common.saving') : t('ai.keyAdd') }}
          </Button>
        </div>
      </form>
    </section>

    <!-- 模型價格 -->
    <section
      id="model-prices"
      :class="[cardClass, 'mt-6 flex scroll-mt-6 flex-col gap-3 p-5 sm:p-[30px]']"
      aria-labelledby="prices-title"
    >
      <h2 id="prices-title" class="text-h2-title text-foreground">{{ t('ai.prices') }}</h2>
      <p class="text-body text-muted-foreground">{{ t('ai.pricesNote') }}</p>
      <!-- 手機：表格 640px 放不下（價格要橫滑才看得到），改成一個模型一張小卡 -->
      <ul class="flex flex-col gap-3 sm:hidden">
        <li
          v-for="m in models.data.value ?? []"
          :key="m.model_id"
          class="flex flex-col gap-1 rounded-lg bg-background px-4 py-3 text-body text-foreground"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-body-lg font-medium">{{ m.name }}</span>
            <StatusTag v-if="m.model_id === defaultModelId" size="sm">{{
              t('ai.currentDefault')
            }}</StatusTag>
          </div>
          <p class="text-muted-foreground">{{ m.description }}</p>
          <dl class="grid grid-cols-2 gap-2">
            <div>
              <dt class="text-muted-foreground">{{ t('ai.perMillionInput') }}</dt>
              <dd>{{ formatUsd(m.input_price_usd) }}</dd>
            </div>
            <div>
              <dt class="text-muted-foreground">{{ t('ai.perMillionOutput') }}</dt>
              <dd>{{ formatUsd(m.output_price_usd) }}</dd>
            </div>
          </dl>
        </li>
      </ul>
      <!-- relative：表頭裡給螢幕報讀器的隱藏文字（sr-only 是 absolute）才不會跑出捲動框、讓整頁可以左右滑 -->
      <div class="relative hidden overflow-x-auto sm:block">
        <table class="w-full min-w-[640px] text-left text-body text-foreground">
          <thead class="text-muted-foreground">
            <tr>
              <th scope="col" class="py-2 font-normal">{{ t('ai.model') }}</th>
              <th scope="col" class="py-2 font-normal">{{ t('ai.description') }}</th>
              <th scope="col" class="py-2 font-normal">{{ t('ai.perMillionInput') }}</th>
              <th scope="col" class="py-2 font-normal">{{ t('ai.perMillionOutput') }}</th>
              <th scope="col" class="py-2">
                <span class="sr-only">{{ t('ai.default') }}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="m in models.data.value ?? []" :key="m.model_id">
              <th scope="row" class="py-2 pr-4 font-normal">{{ m.name }}</th>
              <td class="py-2 pr-4">{{ m.description }}</td>
              <td class="py-2 pr-4">{{ formatUsd(m.input_price_usd) }}</td>
              <td class="py-2 pr-4">{{ formatUsd(m.output_price_usd) }}</td>
              <td class="py-2 text-right">
                <StatusTag v-if="m.model_id === defaultModelId" size="sm">{{
                  t('ai.currentDefault')
                }}</StatusTag>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <ConfirmDialog
      v-model:open="removeOpen"
      :title="t('ai.removeTitle')"
      :description="t('ai.removeDescription', { key: removing?.masked_key ?? '' })"
      :confirm-text="t('common.remove')"
      destructive
      :loading="removeKey.isPending.value"
      @confirm="removing && removeKey.mutate(removing.id)"
    />
  </div>
</template>
