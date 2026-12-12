<script setup lang="ts">
/**
 * 學生：和導魷對話（聊天畫面）。對應 Figma「P07_Student_Question」（node 171:280）。
 * 對話的資料和流程（讀對話、送出、串流、重試、回合、達成目標視窗、提早結束、結束跳報告）
 * 都在 useDialogueSession（結束轉場也在那裡），這裡只管畫面：捲動、語音輸入、朗讀，
 * 以及「導魷覺得心滿意足」視窗的慶祝：上方放會動的導魷，第一次打開時噴一次彩帶（design-lab 方案 05，不含蓋章和音效）。
 * 語音輸入用瀏覽器內建的語音辨識（useSpeechInput）；AI 訊息下面的喇叭用瀏覽器語音朗讀。
 * 標題右邊有「沉浸模式」開關（預設關，螢幕橫放才能開）：打開後訊息列表和輸入列換成 StoryMode
 * （design-lab 12 號組合版：海底遺跡舞台、導魷 Live2D 立繪、字幕、小魷查詢小幫手），各視窗共用。
 */
import { computed, defineAsyncComponent, nextTick, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import AppBanner from '@/components/common/AppBanner.vue'
import ChatBubble from '@/components/common/ChatBubble.vue'
import ChatInput from '@/components/common/ChatInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import PageTitle from '@/components/common/PageTitle.vue'
import QueryState from '@/components/common/QueryState.vue'
import SpeakButton from '@/components/common/SpeakButton.vue'
import SquidMascot from '@/components/common/SquidMascot.vue'
import { RefreshIcon, SpinnerIcon } from '@/components/icons'
import ImmersiveToggle from '@/components/story/ImmersiveToggle.vue'
import { Button } from '@/components/ui/button'
import { useDialogueSession } from '@/composables/useDialogueSession'
import { useImmersiveMode } from '@/composables/useImmersiveMode'
import { burstParticles } from '@/composables/useParticleBurst'
import { useSpeechInput } from '@/composables/useSpeechInput'
import { messageEnter, scrollChatToEnd } from '@/composables/useTactile'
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
  sessionId,
  loading,
  loadError,
  retryLoad,
  translationFailed,
  showingOriginal,
  reloadingMessages,
  retryTranslation,
  loadOriginal,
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
})

// 沉浸模式：開關記在瀏覽器；螢幕是直的時候不提供，一律用聊天畫面
const {
  enabled: immersive,
  available: immersiveAvailable,
  active: immersiveActive,
} = useImmersiveMode()

// 捲到最下面：多一則訊息、AI 回覆每收到一段、出現結束分隔線（沉浸模式不用捲）
const listEnd = useTemplateRef<HTMLElement>('listEnd')
function scrollToBottom() {
  if (immersiveActive.value) return
  void nextTick(() => scrollChatToEnd(listEnd.value))
}
watch(() => messages.value.length, scrollToBottom)
watch(() => messages.value[messages.value.length - 1]?.content, scrollToBottom)
watch(ending, (isEnding) => {
  if (isEnding) scrollToBottom()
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
  },
})
function handleMic() {
  if (!speech.isListening.value) draftBeforeSpeech = draft.value.trim()
  speech.toggle()
}

const studentName = computed(() => authStore.user?.name ?? t('common.student'))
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
        <template #after-title>
          <!-- 照 Figma：靠右、跟對話框右邊對齊（對話框最寬 1000px、置中）；沉浸模式開關在「提早結束」左邊 -->
          <div class="ml-auto flex items-center gap-4 lg:mr-[max(0px,calc((100%-1000px)/2))]">
            <ImmersiveToggle
              v-if="!finished && !closed"
              v-model="immersive"
              :unavailable="!immersiveAvailable"
            />
            <!-- 主色按鈕 -->
            <Button
              v-if="showFinishButton"
              size="sm"
              :disabled="isStreaming || finishEarly.isPending.value || endNow.isPending.value"
              @click="onFinishButton"
              >{{ t('chat.finishEarly') }}</Button
            >
          </div>
        </template>
      </PageTitle>
      <QueryState
        class="mx-auto mt-4 max-w-[1000px]"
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
                {{ reloadingMessages ? t('chat.translationRetrying') : t('chat.translationRetry') }}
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
            @send="send"
            @mic="handleMic"
          />
          <TransitionGroup
            v-else
            tag="ol"
            :css="false"
            :class="[cardClass, 'flex flex-col gap-[22px] px-4 py-2 sm:px-5']"
            :aria-label="t('chat.log')"
            aria-live="polite"
            @before-enter="messageEnter.beforeEnter"
            @enter="messageEnter.enter"
          >
            <li v-for="(message, index) in messages" :key="index" class="flex flex-col">
              <ChatBubble
                :from="message.sender"
                :name="message.sender === 'student' ? studentName : undefined"
                :pending="message.pending"
                >{{ message.content }}
                <template v-if="message.sender === 'ai' && !message.pending" #after>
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
      <div ref="listEnd" />
    </div>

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

    <div class="sticky bottom-0 z-10">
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
        @send="send"
        @mic="handleMic"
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
