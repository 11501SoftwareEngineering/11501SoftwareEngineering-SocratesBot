<script setup lang="ts">
/**
 * 學生：和導魷對話（聊天畫面）。對應 Figma「P07_Student_Question」（node 171:280）。
 * 對話的資料和流程（讀對話、送出、串流、重試、回合、達成目標視窗、提早結束、結束跳報告）
 * 都在 useDialogueSession（結束轉場也在那裡），這裡只管畫面：捲動、語音輸入、朗讀，
 * 以及「導魷覺得心滿意足」視窗的慶祝：上方放會動的導魷，第一次打開時噴一次彩帶（design-lab 方案 05，不含蓋章和音效）。
 * 語音輸入用瀏覽器內建的語音辨識（useSpeechInput）；AI 訊息下面的喇叭用瀏覽器語音朗讀。
 * 查詢小幫手（#309，components/student/LookupPanel.vue）：
 *   - 大螢幕在對話右邊（可以邊回答邊查），小螢幕從下方滑出；標題列的「查詢」按鈕打開／收起
 *   - 在對話裡選取文字 → 旁邊跳出「查詢」按鈕 → 打開查詢視窗並自動送出「「…」在這段對話裡是什麼意思？」
 *   - 查詢不算回合、不寫進報告；對話結束後只能看紀錄
 * 標題右邊有「沉浸模式」按鈕（預設關，螢幕橫放才能開）：打開後訊息列表和輸入列換成 StoryMode
 * （design-lab 12 號組合版：海底遺跡舞台、導魷 Live2D 立繪、字幕）。沉浸模式裡查詢改由舞台上的
 * 小魷（SquidHelper，用同一組查詢 API）負責，右邊的查詢小幫手和「查詢」按鈕先收起來。
 * 沉浸模式預設全螢幕：舞台鋪滿整個視窗；舞台選單的「縮小」改成放在頁面裡（標題列還在），選擇記在瀏覽器。
 * 進入全螢幕時順便請瀏覽器進入真正的全螢幕（連網址列都藏起來），學生按 Esc 離開瀏覽器全螢幕時
 * 舞台還是鋪滿視窗，不會跳回聊天畫面。
 * 按麥克風就是連續對話（#304，useContinuousVoice）：講完停頓 1.5 秒自動送出（輸入框底下的線縮完就送），
 * 導魷回答完自動唸出來，唸完自動再開始聽；再按一次麥克風停止。聽的時候點輸入框＝不送出、改成自己打字。
 */
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  useTemplateRef,
  watch,
  type ComponentPublicInstance,
} from 'vue'
import { useRoute } from 'vue-router'
import AppBanner from '@/components/common/AppBanner.vue'
import ChatBubble from '@/components/common/ChatBubble.vue'
import ChatInput from '@/components/common/ChatInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PageTitle from '@/components/common/PageTitle.vue'
import QueryState from '@/components/common/QueryState.vue'
import SpeakButton from '@/components/common/SpeakButton.vue'
import SquidMascot from '@/components/common/SquidMascot.vue'
import { RefreshIcon, SearchIcon, SpinnerIcon } from '@/components/icons'
import ImmersiveButton from '@/components/story/ImmersiveButton.vue'
import LookupPanel from '@/components/student/LookupPanel.vue'
import { Button } from '@/components/ui/button'
import { useDialogueSession } from '@/composables/useDialogueSession'
import { useContinuousVoice } from '@/composables/useContinuousVoice'
import { useImmersiveMode } from '@/composables/useImmersiveMode'
import { burstParticles } from '@/composables/useParticleBurst'
import { useSpeechInput } from '@/composables/useSpeechInput'
import { followChatToEnd, messageEnter, scrollChatToEnd } from '@/composables/useTactile'
import { cardClass } from '@/lib/ui'
import { useAuthStore } from '@/stores/auth'
import { useI18n } from 'vue-i18n'

// 沉浸模式：另外一個 chunk，打開才下載
const StoryMode = defineAsyncComponent(() => import('@/components/story/StoryMode.vue'))

const { t } = useI18n()
const route = useRoute()
const authStore = useAuthStore()
const courseId = computed(() => String(route.params.courseId ?? ''))
const topicId = computed(() => String(route.params.topicId ?? ''))

const {
  course,
  topic,
  loading,
  loadError,
  retryLoad,
  translationFailed,
  showingOriginal,
  reloadingMessages,
  retryTranslation,
  loadOriginal,
  sessionId,
  messages,
  maxTurns,
  remaining,
  goalReached,
  status,
  finished,
  closed,
  ending,
  endingText,
  draft,
  sendError,
  isStreaming,
  send,
  consentOpen,
  consentError,
  endNow,
  showFinishButton,
  onFinishButton,
  finishOpen,
  finishError,
  finishEarly,
} = useDialogueSession({
  courseId,
  topicId,
  // 送出時還在聽的話就停掉，不然辨識結果會再填回輸入框
  onBeforeSend: () => speech.cancel(),
  // 沉浸模式的字幕（StoryDialogue）自己有打字機，這裡就不要再打一次
  instantReply: () => immersiveActive.value,
})

// 沉浸模式：開關記在瀏覽器；螢幕是直的時候不提供，一律用聊天畫面
const {
  enabled: immersive,
  available: immersiveAvailable,
  active: immersiveActive,
  fullscreen: immersiveFull,
  logOpen: immersiveLog,
} = useImmersiveMode()

// 進入沉浸模式、按「全螢幕」（使用者點擊）時請瀏覽器全螢幕；瀏覽器不支援（例如 iPhone）或拒絕就只鋪滿視窗
watch([immersive, immersiveFull], ([on, full]) => {
  const root = document.documentElement
  if (on && full && immersiveAvailable.value && !document.fullscreenElement) {
    root.requestFullscreen?.()?.catch(() => {})
  }
})
// 離開沉浸模式、按「縮小」、轉成直的：一起離開瀏覽器全螢幕
watch([immersiveActive, immersiveFull], ([on, full]) => {
  if (!(on && full) && document.fullscreenElement) document.exitFullscreen?.()?.catch(() => {})
})

// 捲到最下面（沉浸模式不用捲）：
// - 多一則訊息（進入頁面、學生送出）：一定捲到底
// - AI 回覆每顯示一段、出現結束分隔線：學生往上捲去看之前的訊息時不拉回來
const listEnd = useTemplateRef<HTMLElement>('listEnd')
function scrollToBottom(scroll: typeof scrollChatToEnd) {
  if (immersiveActive.value) return
  void nextTick(() => scroll(listEnd.value))
}
watch(
  () => messages.value.length,
  (count, before) => scrollToBottom(count > before ? scrollChatToEnd : followChatToEnd),
)
watch(
  () => messages.value[messages.value.length - 1]?.content,
  () => scrollToBottom(followChatToEnd),
)
watch(ending, (isEnding) => {
  if (isEnding) scrollToBottom(followChatToEnd)
})

// 「導魷覺得心滿意足」視窗第一次打開時噴一次彩帶；之後再打開不噴，慶祝太多次就不特別了
let celebrated = false
watch(
  consentOpen,
  (isOpen) => {
    if (!isOpen || celebrated) return
    celebrated = true
    // 等視窗彈出來再噴（減少動態效果時 burstParticles 什麼都不做）
    setTimeout(
      () =>
        burstParticles(window.innerWidth / 2, window.innerHeight * 0.4, {
          kind: 'confetti',
          count: 70,
        }),
      150,
    )
  },
  { immediate: true },
)

// 語音輸入：開始說話前輸入框已經有的文字保留在前面，後面接辨識出來的內容
let draftBeforeSpeech = ''
const speech = useSpeechInput({
  onText: (text) => {
    draft.value = draftBeforeSpeech ? `${draftBeforeSpeech} ${text}` : text
    voice.heard(text)
  },
})

// 按麥克風＝連續對話：講完自動送出 → 導魷回答完自動唸 → 唸完自動再聽
const outOfTurns = computed(() => maxTurns.value > 0 && remaining.value <= 0)
const voice = useContinuousVoice({
  speech: {
    isListening: speech.isListening,
    errorCode: speech.errorCode,
    start: () => {
      draftBeforeSpeech = draft.value.trim()
      speech.start()
    },
    stop: speech.stop,
    cancel: speech.cancel,
  },
  draft,
  messages,
  isStreaming,
  canSend: computed(
    () => !!draft.value.trim() && !isStreaming.value && !outOfTurns.value && !loading.value,
  ),
  canListen: computed(
    () =>
      !!sessionId.value &&
      !loading.value &&
      !loadError.value &&
      !finished.value &&
      !closed.value &&
      !ending.value &&
      !consentOpen.value &&
      !finishOpen.value &&
      !outOfTurns.value,
  ),
  send,
})

const studentName = computed(() => authStore.user?.name ?? t('common.student'))

// 查詢小幫手（#309）：大螢幕預設打開（放在對話右邊），小螢幕預設收起（打開時從下方滑出）
const lookupOpen = ref(
  typeof window !== 'undefined' && !!window.matchMedia?.('(min-width: 1024px)').matches,
)
const lookupPanel = useTemplateRef<InstanceType<typeof LookupPanel>>('lookupPanel')
/** 還能查詢：對話開著、沒有在播結束動畫 */
const canLookup = computed(
  () => !!sessionId.value && !finished.value && !closed.value && !ending.value,
)

/** 選取短短的詞就問「這個詞是什麼意思」，選取一長段就問「這段話是什麼意思」 */
const TERM_MAX_LENGTH = 40
const isTouchScreen =
  typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)').matches
// 訊息列表是 TransitionGroup（元件），ref 拿到的是元件實例，真正的 <ol> 在 $el
const chatLog = useTemplateRef<ComponentPublicInstance>('chatLog')
/** 目前在對話裡選取的文字，和「查詢」按鈕要出現的位置（視窗座標） */
const selection = ref<{ text: string; top: number; left: number; below: boolean } | null>(null)

function readSelection() {
  const picked = window.getSelection()
  const log = chatLog.value?.$el as HTMLElement | undefined
  if (!picked || picked.isCollapsed || picked.rangeCount === 0 || !log) {
    selection.value = null
    return
  }
  const range = picked.getRangeAt(0)
  const text = picked.toString().replace(/\s+/g, ' ').trim()
  if (!text || !log.contains(range.commonAncestorContainer)) {
    selection.value = null
    return
  }
  const rect = range.getBoundingClientRect()
  // 手機會在選取文字上方跳出系統選單（拷貝、查詢…），會蓋住我們的按鈕，所以手機放在下面；
  // 電腦太靠近畫面上緣時也放下面
  const below = isTouchScreen || rect.top < 56
  selection.value = {
    text,
    top: below ? rect.bottom + 8 : rect.top - 8,
    left: Math.min(Math.max(rect.left + rect.width / 2, 64), window.innerWidth - 64),
    below,
  }
}
/** 放開滑鼠／手指、用鍵盤選完之後再讀，拖曳到一半不會一直閃 */
function onSelectEnd() {
  setTimeout(readSelection, 0)
}
/** 選取被取消（點別的地方）就收起按鈕；捲動時位置會跑掉，也先收起 */
function onSelectionChange() {
  if (selection.value && window.getSelection()?.isCollapsed) selection.value = null
}
function hideSelection() {
  selection.value = null
}
onMounted(() => {
  document.addEventListener('selectionchange', onSelectionChange)
  window.addEventListener('scroll', hideSelection, { passive: true })
})
onBeforeUnmount(() => {
  document.removeEventListener('selectionchange', onSelectionChange)
  window.removeEventListener('scroll', hideSelection)
})

function lookupSelection() {
  const picked = selection.value
  if (!picked || !canLookup.value) return
  selection.value = null
  window.getSelection()?.removeAllRanges()
  lookupOpen.value = true
  const question =
    picked.text.length <= TERM_MAX_LENGTH
      ? t('chat.lookup.termQuestion', { label: picked.text })
      : t('chat.lookup.passageQuestion')
  void nextTick(() => lookupPanel.value?.ask(question, picked.text))
}
</script>

<template>
  <div class="flex min-h-full flex-1 flex-col">
    <div class="mx-auto w-full max-w-[1200px] flex-1 px-4 pt-[30px] pb-6">
      <PageTitle
        :title="t('chat.title', { title: topic?.title ?? '…' })"
        :breadcrumbs="[
          { label: t('common.myCourses'), to: { name: 'StudentCourses' } },
          {
            label: course?.name ?? t('common.course'),
            to: { name: 'StudentCourse', params: { courseId } },
          },
        ]"
      >
        <template v-if="sessionId" #after-title>
          <!-- 靠右。查詢視窗收起時跟對話框右邊對齊（對話框最寬 1000px、置中）；打開時跟查詢視窗右邊對齊 -->
          <div
            class="ml-auto flex items-center gap-3"
            :class="(!lookupOpen || immersiveActive) && 'lg:mr-[max(0px,calc((100%-1000px)/2))]'"
          >
            <ImmersiveButton
              v-if="!finished && !closed"
              v-model="immersive"
              :unavailable="!immersiveAvailable"
            />
            <Button
              v-if="!immersiveActive"
              size="sm"
              variant="secondary"
              :title="lookupOpen ? t('chat.lookup.closeLabel') : t('chat.lookup.openLabel')"
              :aria-expanded="lookupOpen"
              aria-controls="chat-lookup"
              @click="lookupOpen = !lookupOpen"
            >
              <SearchIcon class="size-5" />
              {{ t('chat.lookup.open') }}
            </Button>
            <!-- Foundations：主色只給主要按鈕。提早結束不是主要動作，跟旁邊一樣用次要按鈕 -->
            <Button
              v-if="showFinishButton"
              size="sm"
              variant="secondary"
              :disabled="isStreaming || finishEarly.isPending.value || endNow.isPending.value"
              @click="onFinishButton"
              >{{ t('chat.finishEarly') }}</Button
            >
          </div>
        </template>
      </PageTitle>
      <div class="mt-4 flex items-start gap-6">
        <QueryState
          class="mx-auto min-w-0 max-w-[1000px] flex-1"
          :loading="loading"
          :error="translationFailed ? null : loadError"
          :error-text="t('chat.loadError')"
          :skeleton-count="2"
          @retry="retryLoad"
        >
          <!-- 開場翻譯失敗：提醒再試一次，或先看老師的原文，不要卡死在錯誤頁 -->
          <div
            v-if="translationFailed"
            role="alert"
            :class="[cardClass, 'flex flex-col items-center gap-4 px-6 py-10 text-center']"
          >
            <p class="text-body-lg text-foreground">{{ t('chat.translationFailed') }}</p>
            <div class="flex flex-wrap justify-center gap-3">
              <Button :disabled="reloadingMessages" @click="retryTranslation">
                <SpinnerIcon v-if="reloadingMessages" class="animate-spin" />
                {{ reloadingMessages ? t('chat.translationRetrying') : t('chat.translationRetry') }}
                <RefreshIcon v-if="!reloadingMessages" />
              </Button>
              <Button variant="secondary" :disabled="reloadingMessages" @click="loadOriginal">
                {{ t('chat.showOriginal') }}
              </Button>
            </div>
          </div>
          <template v-else>
            <AppBanner v-if="showingOriginal" type="info">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span>{{ t('chat.showingOriginal') }}</span>
                <Button
                  size="sm"
                  class="shrink-0"
                  :disabled="reloadingMessages || isStreaming"
                  @click="retryTranslation"
                >
                  <SpinnerIcon v-if="reloadingMessages" class="animate-spin" />
                  {{
                    reloadingMessages ? t('chat.translationRetrying') : t('chat.translationRetry')
                  }}
                  <RefreshIcon v-if="!reloadingMessages" />
                </Button>
              </div>
            </AppBanner>
            <!--
              key 用「第幾則」而不是 message_id：送出時暫時的 local-／reply- id 會在串流結束後換成後端 id，
              或是校準時整份換成後端紀錄，用 id 當 key 會讓同一則訊息被當成新的而重播進場動畫。
              訊息只會往後加，位置是穩定的。TransitionGroup 預設不會對第一次渲染的歷史訊息跑 enter。
            -->
            <StoryMode
              v-if="immersiveActive"
              v-model:draft="draft"
              v-model:fullscreen="immersiveFull"
              v-model:log-open="immersiveLog"
              :messages="messages"
              :is-streaming="isStreaming"
              :ending="ending"
              :ending-text="endingText"
              :goal-reached="goalReached"
              :remaining="remaining"
              :max-turns="maxTurns"
              :student-name="studentName"
              :session-id="sessionId"
              :can-input="!finished && !closed"
              :disabled="loading || !!loadError"
              :show-mic="speech.supported"
              :recording="speech.isListening.value"
              :voice-on="voice.active.value"
              :title="topic?.title"
              :error="immersiveFull ? sendError || speech.errorMessage.value : ''"
              :countdown="voice.countdown.value"
              :countdown-ms="voice.countdownMs"
              @send="send"
              @mic="voice.toggle"
              @interrupt="voice.interrupt"
            >
              <!-- 縮小時標題列看得到，這兩顆按鈕就在那裡 -->
              <template v-if="immersiveFull" #toolbar>
                <Button
                  v-if="showFinishButton"
                  size="sm"
                  variant="secondary"
                  :disabled="isStreaming || finishEarly.isPending.value || endNow.isPending.value"
                  @click="onFinishButton"
                  >{{ t('chat.finishEarly') }}</Button
                >
                <ImmersiveButton v-model="immersive" />
              </template>
            </StoryMode>
            <TransitionGroup
              v-else
              ref="chatLog"
              tag="ol"
              :css="false"
              :class="[cardClass, 'flex flex-col gap-[22px] px-4 py-2 sm:px-5']"
              :aria-label="t('chat.log')"
              aria-live="polite"
              @before-enter="messageEnter.beforeEnter"
              @enter="messageEnter.enter"
              @mouseup="onSelectEnd"
              @touchend="onSelectEnd"
            >
              <li v-for="(message, index) in messages" :key="index" class="flex flex-col">
                <ChatBubble
                  :from="message.sender"
                  :name="message.sender === 'student' ? studentName : undefined"
                  :pending="message.pending"
                  :pending-label="
                    message.progress ? t(`chat.progress.${message.progress}`) : undefined
                  "
                  >{{ message.content }}
                  <template
                    v-if="message.sender === 'ai' && !message.pending && !message.streaming"
                    #after
                  >
                    <SpeakButton :id="message.message_id" :text="message.content" />
                  </template>
                </ChatBubble>
              </li>
              <li
                v-if="ending"
                key="ending"
                class="chat-ending flex items-center gap-4 py-3"
                role="status"
              >
                <span
                  class="chat-ending-line chat-ending-left h-px flex-1 bg-border"
                  aria-hidden="true"
                />
                <span class="chat-ending-text shrink-0 text-body text-muted-foreground">{{
                  endingText
                }}</span>
                <span
                  class="chat-ending-line chat-ending-right h-px flex-1 bg-border"
                  aria-hidden="true"
                />
              </li>
            </TransitionGroup>

            <div
              v-if="closed"
              :class="[cardClass, 'mt-4 flex flex-col items-center gap-4 p-6 text-center']"
            >
              <p class="text-h2-title text-foreground">
                {{ status === 'abandoned' ? t('chat.abandoned') : t('chat.closed') }}
              </p>
            </div>
          </template>
        </QueryState>
        <!-- 查詢小幫手：大螢幕在對話右邊、跟著畫面固定（高度扣掉上方留白和下面的輸入列）；
             小螢幕從下方滑出、蓋住輸入列。用 v-show：收起時保留進行中的查詢 -->
        <aside
          v-if="sessionId"
          v-show="lookupOpen && !immersiveActive"
          id="chat-lookup"
          class="fixed inset-x-0 bottom-0 z-30 flex h-[70dvh] flex-col p-2 pr-[max(0.5rem,env(safe-area-inset-right))] pb-[max(0.5rem,env(safe-area-inset-bottom))] pl-[max(0.5rem,env(safe-area-inset-left))] lg:sticky lg:inset-auto lg:top-4 lg:z-auto lg:h-[calc(100dvh-9rem)] lg:w-[360px] lg:shrink-0 lg:p-0"
        >
          <LookupPanel
            ref="lookupPanel"
            class="h-full shadow-elevated"
            :session-id="sessionId"
            :disabled="!canLookup"
            @close="lookupOpen = false"
          />
        </aside>
      </div>
      <div ref="listEnd" />
    </div>

    <!-- 選取對話文字時跳出的「查詢」按鈕（pointerdown 先處理，免得點下去時選取就被取消） -->
    <Teleport to="body">
      <Button
        v-if="selection && canLookup && !immersiveActive"
        size="sm"
        variant="secondary"
        class="fixed z-40 -translate-x-1/2 shadow-elevated"
        :class="!selection.below && '-translate-y-full'"
        :style="{ top: `${selection.top}px`, left: `${selection.left}px` }"
        :aria-label="t('chat.lookup.selectionLabel')"
        @pointerdown.prevent="lookupSelection"
        @click="lookupSelection"
      >
        <SearchIcon class="size-5" />
        {{ t('chat.lookup.selection') }}
      </Button>
    </Teleport>

    <ConfirmDialog
      v-model:open="consentOpen"
      bouncy
      :title="t('chat.goalReachedTitle')"
      :description="t('chat.goalReachedDescription')"
      :confirm-text="t('chat.endNow')"
      :cancel-text="t('chat.keepGoing')"
      destructive
      confirm-first
      :loading="endNow.isPending.value"
      :error="consentError"
      @confirm="endNow.mutate()"
    >
      <template #media>
        <SquidMascot :size="110" celebrate />
      </template>
    </ConfirmDialog>

    <ConfirmDialog
      v-model:open="finishOpen"
      :title="t('chat.finishEarlyTitle')"
      :description="t('chat.finishEarlyDescription')"
      :confirm-text="t('chat.finishEarlyConfirm')"
      :loading="finishEarly.isPending.value"
      :error="finishError"
      @confirm="finishEarly.mutate()"
    />

    <div class="sticky bottom-0 z-10 bg-background pb-[env(safe-area-inset-bottom)]">
      <div v-if="sendError || speech.errorMessage.value" class="bg-background px-4 pt-2">
        <AppBanner type="error">{{ sendError || speech.errorMessage.value }}</AppBanner>
      </div>
      <ChatInput
        v-if="!finished && !closed && !immersiveActive"
        v-model="draft"
        :remaining="maxTurns ? remaining : undefined"
        :total="maxTurns || undefined"
        :sending="isStreaming"
        :disabled="loading || !!loadError"
        :show-mic="speech.supported"
        :recording="speech.isListening.value"
        :voice-on="voice.active.value"
        :countdown="voice.countdown.value"
        :countdown-ms="voice.countdownMs"
        @send="send"
        @mic="voice.toggle"
        @interrupt="voice.interrupt"
      />
    </div>
  </div>
</template>

<style scoped>
/* 結束分隔線：兩條線從中間往左右展開，文字淡入 */
@media (prefers-reduced-motion: no-preference) {
  .chat-ending-line {
    animation: chat-ending-grow 600ms ease-out both;
  }
  .chat-ending-left {
    transform-origin: right;
  }
  .chat-ending-right {
    transform-origin: left;
  }
  .chat-ending-text {
    animation: chat-ending-fade 400ms ease-out 200ms both;
  }
}
@keyframes chat-ending-grow {
  from {
    transform: scaleX(0);
  }
  to {
    transform: scaleX(1);
  }
}
@keyframes chat-ending-fade {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}
</style>
