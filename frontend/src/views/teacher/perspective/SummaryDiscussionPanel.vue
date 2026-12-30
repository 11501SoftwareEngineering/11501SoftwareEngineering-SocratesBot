<script setup lang="ts">
/**
 * 全班觀點 →「摘要審閱」右邊的「與 AI 討論分類」（#307）。
 *   老師對目前的分組不滿意 → 在這裡跟 AI 討論（POST /summary/discuss，不存檔）
 *   → AI 有給 regroup_instruction 時，那則回覆下面會附一張「AI 建議的分類方式」卡片
 *   → 按卡片上的「依此重新分類」＝ emit('regroup')，由 PerspectiveView 呼叫 POST /summary 帶 { guidance }
 *   → 背景重新分組、輪詢，完成後取代目前的草稿，這裡補一則「已更新草稿」
 *
 * 對話只放在畫面上（重新整理頁面就清掉），後端每次都收整段對話。
 * 視窗固定高度，對話變多時在視窗裡往上捲看紀錄；建議卡片跟著對話一起捲，不會擋住訊息。
 * 只有最新的一張建議可以按；舊的會標示「已有較新的建議」，送出的那張標示「已送出重新分類」。
 * 重新分類中這個元件不會被拿掉（PerspectiveView 放在摘要外面），所以對話會留著。
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useMutation } from '@tanstack/vue-query'
import { DISCUSSION_TEXT_LIMIT, summariesApi, type DiscussionMessage } from '@/api/summaries'
import AppBanner from '@/components/common/AppBanner.vue'
import ChatBubble from '@/components/common/ChatBubble.vue'
import ChatInput from '@/components/common/ChatInput.vue'
import { CloseRingIcon, RefreshIcon, SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { cardClass } from '@/lib/ui'
import { getApiErrorMessage } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps<{
  topicId: string
  /** 背景正在整理摘要 */
  preparing: boolean
  /** 背景整理失敗 */
  failed: boolean
  /** 正在送出重新分類 */
  regrouping: boolean
}>()
const emit = defineEmits<{ regroup: [guidance: string]; close: [] }>()

/** 畫面上的一則：老師、AI（可能附建議的分類方式），或系統提示（不送給後端） */
type Entry =
  | { role: 'teacher'; content: string }
  | { role: 'assistant'; content: string; instruction: string | null }
  | { role: 'note'; content: string }

const entries = ref<Entry[]>([])
const draft = ref('')
const error = ref('')
/** 已經按下「依此重新分類」的那則 AI 回覆（entries 的位置） */
const appliedIndex = ref<number | null>(null)
/** 按下「依此重新分類」之後在等結果：requested 是還沒開始整理，running 是背景正在整理 */
const waiting = ref<'requested' | 'running' | null>(null)

/** 最新一張建議卡片的位置；只有這張可以按 */
const latestProposal = computed(() => {
  for (let i = entries.value.length - 1; i >= 0; i--) {
    const entry = entries.value[i]
    if (entry?.role === 'assistant' && entry.instruction) return i
  }
  return -1
})

/** 送給後端的對話：只有老師和 AI 的文字 */
const history = (): DiscussionMessage[] =>
  entries.value.flatMap((e) => (e.role === 'note' ? [] : [{ role: e.role, content: e.content }]))

const list = ref<HTMLElement>()
function scrollToEnd() {
  void nextTick(() => {
    const el = list.value
    if (el) el.scrollTop = el.scrollHeight
  })
}
/** AI 回覆可能很長：捲到這則的開頭，讓老師從第一行讀起 */
function scrollToEntry(index: number) {
  void nextTick(() => {
    const el = list.value
    const target = el?.querySelector<HTMLElement>(`[data-entry="${index}"]`)
    if (el && target) el.scrollTop = Math.max(target.offsetTop - 12, 0)
  })
}

/** 收起時來的訊息沒辦法捲動，打開時由外面呼叫 */
const showLatest = () => scrollToEntry(entries.value.length - 1)
defineExpose({ showLatest })

const discuss = useMutation({
  mutationFn: (messages: DiscussionMessage[]) => summariesApi.discuss(props.topicId, messages),
  onSuccess: (data) => {
    error.value = ''
    entries.value.push({
      role: 'assistant',
      content: data.reply,
      instruction: data.regroup_instruction,
    })
    scrollToEntry(entries.value.length - 1)
  },
  onError: (err) => {
    // 送不出去：把訊息放回輸入框，讓老師可以直接再送一次
    const last = entries.value[entries.value.length - 1]
    if (last?.role === 'teacher') {
      entries.value.pop()
      draft.value = last.content
    }
    error.value = getApiErrorMessage(err, t('perspective.discussion.failed'))
  },
})

const busy = computed(() => props.preparing || props.regrouping)

function send(text: string) {
  if (text.length > DISCUSSION_TEXT_LIMIT) {
    error.value = t('perspective.discussion.tooLong', { max: DISCUSSION_TEXT_LIMIT })
    return
  }
  error.value = ''
  entries.value.push({ role: 'teacher', content: text })
  draft.value = ''
  scrollToEnd()
  discuss.mutate(history())
}

function regroup(index: number) {
  const entry = entries.value[index]
  if (entry?.role !== 'assistant' || !entry.instruction || busy.value) return
  appliedIndex.value = index
  waiting.value = 'requested'
  entries.value.push({ role: 'note', content: t('perspective.discussion.regrouping') })
  emit('regroup', entry.instruction)
  scrollToEnd()
}

// 重新分類結束（草稿會被取代，版本號不一定變，所以看整理的狀態）。
// 沒有開始整理就結束，代表送出失敗；失敗時同一張卡片可以再按
watch([() => props.regrouping, () => props.preparing], ([regrouping, preparing]) => {
  if (!waiting.value) return
  if (preparing) waiting.value = 'running'
  if (regrouping || preparing) return
  const done = waiting.value === 'running' && !props.failed
  waiting.value = null
  if (!done) appliedIndex.value = null
  entries.value.push({
    role: 'note',
    content: t(done ? 'perspective.discussion.regrouped' : 'perspective.discussion.regroupFailed'),
  })
  scrollToEnd()
})
</script>

<template>
  <section
    :class="[cardClass, 'flex min-h-0 flex-col overflow-hidden']"
    :aria-label="t('perspective.discussion.title')"
  >
    <header class="flex shrink-0 items-center gap-3 border-b border-border px-4 py-3">
      <h3 class="min-w-0 flex-1 text-h2-title text-foreground">
        {{ t('perspective.discussion.title') }}
      </h3>
      <button
        type="button"
        class="flex size-8 shrink-0 items-center justify-center rounded-full outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50"
        :aria-label="t('perspective.discussion.closeLabel')"
        @click="emit('close')"
      >
        <CloseRingIcon class="size-6" />
      </button>
    </header>

    <div ref="list" class="relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-4 py-4">
      <p v-if="!entries.length" class="text-body text-muted-foreground">
        {{ t('perspective.discussion.intro') }}
      </p>
      <div v-for="(entry, i) in entries" :key="i" :data-entry="i" class="flex shrink-0 flex-col">
        <p
          v-if="entry.role === 'note'"
          role="status"
          class="self-center rounded-lg bg-muted px-3 py-1.5 text-center text-body text-muted-foreground"
        >
          {{ entry.content }}
        </p>
        <ChatBubble
          v-else-if="entry.role === 'teacher'"
          from="student"
          :name="t('perspective.discussion.you')"
        >
          {{ entry.content }}
        </ChatBubble>
        <ChatBubble v-else from="ai">
          {{ entry.content }}
          <template v-if="entry.instruction" #after>
            <div
              class="flex w-full flex-col gap-2 rounded-2xl border border-primary bg-card px-4 py-3"
            >
              <p class="text-body-lg text-foreground">
                {{ t('perspective.discussion.proposalTitle') }}
              </p>
              <p class="text-body whitespace-pre-line text-foreground [overflow-wrap:anywhere]">
                {{ entry.instruction }}
              </p>
              <template v-if="i === appliedIndex">
                <p class="text-body text-muted-foreground">
                  {{ t('perspective.discussion.applied') }}
                </p>
              </template>
              <template v-else-if="i === latestProposal">
                <p class="text-body text-muted-foreground">
                  {{ t('perspective.discussion.regroupHint') }}
                </p>
                <Button
                  class="self-start"
                  :disabled="busy || discuss.isPending.value"
                  @click="regroup(i)"
                >
                  <SpinnerIcon v-if="busy" class="animate-spin" />
                  <RefreshIcon v-else />
                  {{ t('perspective.discussion.regroup') }}
                </Button>
              </template>
              <p v-else class="text-body text-muted-foreground">
                {{ t('perspective.discussion.superseded') }}
              </p>
            </div>
          </template>
        </ChatBubble>
      </div>
      <ChatBubble v-if="discuss.isPending.value" class="shrink-0" from="ai" pending />
    </div>

    <AppBanner v-if="error" type="error" class="mx-4 mb-2 shrink-0">{{ error }}</AppBanner>

    <ChatInput
      v-model="draft"
      :show-mic="false"
      :sending="discuss.isPending.value"
      :disabled="busy"
      :placeholder="
        busy ? t('perspective.discussion.busyPlaceholder') : t('perspective.discussion.placeholder')
      "
      @send="send"
    />
  </section>
</template>
