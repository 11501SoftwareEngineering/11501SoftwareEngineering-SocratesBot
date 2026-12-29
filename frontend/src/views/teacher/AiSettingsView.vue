<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
/**
 * 老師：AI 用量與金鑰。對應 Figma「P14_Teacher_AI」（node 750:2506）、「P14_NoKey」（1022:3121）、
 * 「P14_RemoveKey」（750:2599）。
 *   本月用量：月份、更新時間、「更新」；總 Token／輸入／輸出／請求次數／本月花費；各階段用量
 *   API key：最多 10 把，由上往下依序使用；新增、拖曳調整順序、移除（先確認）
 *   新活動預設模型：平常只顯示目前的模型與價格；按「修改」才出現輸入框、測試、儲存與建議模型
 *     輸入任何 OpenRouter 模型 ID → 測試（先免費查詢，再真的送一次請求）→ 通過才能儲存
 *     建議模型列出參考價格；「填入」只填入輸入框，「介紹」另開該模型的 OpenRouter 頁面
 *     「取消」放棄修改，回到目前儲存的模型
 * API：GET /users/me/ai/usage、GET /users/me/ai/settings、POST /users/me/ai/api-keys、
 *      PUT /users/me/ai/api-keys/order、DELETE /users/me/ai/api-keys/{id}、
 *      POST /users/me/ai/model/test、PATCH /users/me/ai/model、GET /users/me/ai/model/price、
 *      GET /inquiry-models
 */
import { computed, nextTick, ref, watch } from 'vue'
import { isAxiosError } from 'axios'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { GripVertical } from '@lucide/vue'
import {
  aiApi,
  aiKeys,
  formatPrice,
  formatUsd,
  MODEL_ID_MAX,
  MODEL_ID_PATTERN,
  OPENROUTER_MODELS_URL,
  openRouterModelUrl,
  USAGE_STAGES,
  type AiSettings,
  type ApiKey,
  type ModelPrice,
  type ModelTest,
} from '@/api/ai'
import { courseKeys } from '@/api/courses'
import { topicKeys, topicsApi } from '@/api/topics'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PageTitle from '@/components/common/PageTitle.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { ExternalIcon, RefreshIcon, SpinnerIcon } from '@/components/icons'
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

// 預設模型：測試結果只對當時測的 ID 有效，改了輸入就要重測
const defaultModel = computed(() => settings.data.value?.default_model)
const priceQuery = useQuery({
  queryKey: computed(() => aiKeys.modelPrice(defaultModel.value?.id)),
  queryFn: aiApi.modelPrice,
  enabled: computed(() => !!defaultModel.value),
  staleTime: 10 * 60_000,
})
function priceLabel(price: ModelPrice | undefined) {
  if (price?.input_price_usd == null || price.output_price_usd == null)
    return t('ai.modelPriceUnknown')
  return t('ai.modelPrice', {
    input: formatPrice(price.input_price_usd),
    output: formatPrice(price.output_price_usd),
  })
}
const priceText = computed(() => {
  if (priceQuery.isPending.value) return t('common.loading')
  const price = priceQuery.data.value
  // 剛在別的分頁換過模型時，回來的可能是另一個模型的價格
  return priceLabel(price?.model_id === defaultModel.value?.id ? price : undefined)
})
const editingModel = ref(false)
const modelInput = ref('')
const modelId = computed(() => modelInput.value.trim())
const modelError = ref('')
const modelNotice = ref('')
const lastTest = ref<ModelTest>()
const modelTest = computed(() =>
  lastTest.value?.model_id === modelId.value ? lastTest.value : undefined,
)
watch(modelId, () => (modelError.value = ''))
async function editModel() {
  modelInput.value = defaultModel.value?.id ?? ''
  modelError.value = ''
  modelNotice.value = ''
  lastTest.value = undefined
  editingModel.value = true
  await nextTick()
  document.getElementById('model-id')?.focus()
}
async function closeModelEditor() {
  editingModel.value = false
  // 按下的按鈕消失了，焦點回到「修改」
  await nextTick()
  document.getElementById('model-edit')?.focus()
}
const testModel = useMutation({
  mutationFn: (id: string) => aiApi.testModel(id),
  onSuccess: (result) => {
    lastTest.value = result
    // 儲存後直接顯示這次查到的價格，不用再等
    if (result.input_price_usd != null)
      queryClient.setQueryData<ModelPrice>(aiKeys.modelPrice(result.model_id), result)
    void queryClient.invalidateQueries({ queryKey: aiKeys.usage })
  },
  onError: (err, id) => {
    if (id === modelId.value) modelError.value = getApiErrorMessage(err)
  },
})
const setModel = useMutation({
  mutationFn: (id: string) => aiApi.setDefaultModel(id),
  onSuccess: ({ default_model }) => {
    modelNotice.value = t('ai.modelSaved')
    // 先換成新模型再收起，不會閃過舊的
    queryClient.setQueryData<AiSettings>(aiKeys.settings, (old) => old && { ...old, default_model })
    void closeModelEditor()
    void queryClient.invalidateQueries({ queryKey: aiKeys.settings })
  },
  onError: (err) => {
    // 例如另一個分頁剛測了別的模型：這裡的通過已經不算數，要重測
    lastTest.value = undefined
    modelError.value = getApiErrorMessage(err, t('errors.saveFailed'))
  },
})
const modelBusy = computed(() => testModel.isPending.value || setModel.isPending.value)
const canSaveModel = computed(
  () => !!modelTest.value?.ok && modelId.value !== defaultModel.value?.id && !modelBusy.value,
)
const modelMessage = computed(
  () =>
    modelError.value ||
    (modelTest.value?.reason ? t(`ai.modelFailed.${modelTest.value.reason}`) : ''),
)
function submitModelTest() {
  modelError.value = ''
  lastTest.value = undefined
  if (!MODEL_ID_PATTERN.test(modelId.value) || modelId.value.length > MODEL_ID_MAX) {
    modelError.value = t('ai.modelFormat')
    return
  }
  testModel.mutate(modelId.value)
}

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

    <!-- 新活動預設模型 -->
    <section
      :class="[cardClass, 'mt-6 flex flex-col gap-4 p-5 sm:p-[30px]']"
      aria-labelledby="model-title"
    >
      <h2 id="model-title" class="text-h2-title text-foreground">{{ t('ai.defaultModel') }}</h2>
      <template v-if="!editingModel">
        <div
          v-if="defaultModel"
          class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-background px-4 py-3 text-body text-foreground"
        >
          <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">
            <p class="text-h2-title">{{ defaultModel.name }}</p>
            <p class="mt-2 text-muted-foreground">{{ priceText }}</p>
          </div>
          <a
            :href="openRouterModelUrl(defaultModel.id)"
            target="_blank"
            rel="noopener noreferrer"
            class="touch-target flex shrink-0 items-center gap-1 rounded text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
            :aria-label="t('ai.modelAboutNamed', { name: defaultModel.name })"
            >{{ t('ai.modelAbout') }} <ExternalIcon class="size-5" aria-hidden="true"
          /></a>
          <Button
            id="model-edit"
            type="button"
            variant="secondary"
            :disabled="!settings.data.value?.configured"
            @click="editModel"
            >{{ t('ai.modelEdit') }}</Button
          >
        </div>
        <p class="text-body text-muted-foreground">
          {{
            settings.data.value?.configured === false
              ? t('ai.modelNeedKey')
              : t('ai.modelPriceNote')
          }}
        </p>
        <AppBanner v-if="modelNotice" type="success">{{ modelNotice }}</AppBanner>
      </template>
      <template v-else>
        <form class="flex flex-col gap-3" @submit.prevent="submitModelTest">
          <label for="model-id" class="text-body text-muted-foreground">{{
            t('ai.modelId')
          }}</label>
          <Input
            id="model-id"
            v-model="modelInput"
            autocomplete="off"
            autocapitalize="none"
            spellcheck="false"
            class="h-12 text-body-lg"
            placeholder="openai/gpt-6-luna"
            :disabled="modelBusy"
            :aria-invalid="!!modelMessage"
            :aria-describedby="modelMessage ? 'model-id-error model-id-hint' : 'model-id-hint'"
          />
          <p id="model-id-hint" class="whitespace-pre-line text-body text-muted-foreground">
            {{ t('ai.modelHint') }}
          </p>
          <p
            v-if="modelMessage"
            id="model-id-error"
            role="alert"
            class="text-body text-destructive"
          >
            {{ modelMessage }}
          </p>
          <AppBanner v-else-if="modelTest?.ok" type="success">
            <p>{{ t('ai.modelPassed', { s: (modelTest.latency_ms / 1000).toFixed(1) }) }}</p>
            <p>{{ priceLabel(modelTest) }}</p>
          </AppBanner>
          <div class="flex flex-wrap justify-end gap-3">
            <Button
              type="button"
              variant="secondary"
              :disabled="modelBusy"
              @click="closeModelEditor"
              >{{ t('common.cancel') }}</Button
            >
            <Button
              type="submit"
              variant="secondary"
              :disabled="
                modelBusy ||
                !modelId ||
                modelId === defaultModel?.id ||
                !settings.data.value?.configured
              "
            >
              <SpinnerIcon v-if="testModel.isPending.value" class="animate-spin" />
              {{ testModel.isPending.value ? t('ai.modelTesting') : t('ai.modelTest') }}
            </Button>
            <Button type="button" :disabled="!canSaveModel" @click="setModel.mutate(modelId)">
              {{ setModel.isPending.value ? t('common.saving') : t('common.save') }}
            </Button>
          </div>
        </form>

        <h3 class="text-body-lg font-medium text-foreground">{{ t('ai.modelSuggested') }}</h3>
        <p class="text-body text-muted-foreground">{{ t('ai.modelPriceNote') }}</p>
        <ul class="grid grid-cols-1 gap-2 sm:grid-cols-2">
          <li
            v-for="m in models.data.value ?? []"
            :key="m.model_id"
            class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-background px-4 py-3 text-body text-foreground"
          >
            <div class="min-w-0 flex-1 [overflow-wrap:anywhere]">
              <p>{{ m.name }}</p>
              <p class="text-muted-foreground">
                {{
                  t('ai.modelPrice', {
                    input: formatUsd(m.input_price_usd),
                    output: formatUsd(m.output_price_usd),
                  })
                }}
              </p>
            </div>
            <a
              :href="openRouterModelUrl(m.model_id)"
              target="_blank"
              rel="noopener noreferrer"
              class="touch-target flex shrink-0 items-center gap-1 rounded text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
              :aria-label="t('ai.modelAboutNamed', { name: m.name })"
              >{{ t('ai.modelAbout') }} <ExternalIcon class="size-5" aria-hidden="true"
            /></a>
            <Button
              type="button"
              variant="secondary"
              :aria-label="t('ai.modelUseNamed', { name: m.name })"
              :disabled="modelBusy || modelId === m.model_id"
              @click="modelInput = m.model_id"
              >{{ t('ai.modelUse') }}</Button
            >
          </li>
        </ul>
        <a
          :href="OPENROUTER_MODELS_URL"
          target="_blank"
          rel="noopener noreferrer"
          class="flex w-fit items-center gap-1 rounded text-body text-primary-dark outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >{{ t('ai.viewPrices') }} <ExternalIcon class="size-5 shrink-0" aria-hidden="true"
        /></a>
      </template>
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
