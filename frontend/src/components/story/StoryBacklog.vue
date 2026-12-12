<script setup lang="ts">
/**
 * 回顧紀錄：用一般聊天的樣子（ChatBubble）列出到目前為止的所有對話，在視窗裡捲動。
 *
 * 用法：<StoryBacklog v-model:open="backlogOpen" :messages="messages" student-name="小明" />
 */
import { useI18n } from 'vue-i18n'
import ChatBubble from '@/components/common/ChatBubble.vue'
import SpeakButton from '@/components/common/SpeakButton.vue'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import type { DisplayMessage } from '@/composables/useDialogueSession'

const { t } = useI18n()

defineProps<{ messages: DisplayMessage[]; studentName: string }>()
const open = defineModel<boolean>('open', { default: false })
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent
      class="flex max-h-[85dvh] w-[calc(100%-2rem)] flex-col gap-4 rounded-2xl border-0 bg-card p-6 shadow-elevated sm:max-w-[800px]"
    >
      <DialogHeader class="gap-1 text-left sm:text-left">
        <DialogTitle class="text-header font-medium text-foreground">{{
          t('story.backlog')
        }}</DialogTitle>
        <DialogDescription class="sr-only">{{ t('story.backlogDescription') }}</DialogDescription>
      </DialogHeader>
      <ol class="flex min-h-0 flex-col gap-[22px] overflow-y-auto pr-1" :aria-label="t('chat.log')">
        <template v-for="message in messages" :key="message.message_id">
          <li v-if="!message.pending" class="flex flex-col">
            <ChatBubble
              :from="message.sender"
              :name="message.sender === 'student' ? studentName : undefined"
              >{{ message.content }}
              <template v-if="message.sender === 'ai'" #after>
                <SpeakButton :id="`backlog-${message.message_id}`" :text="message.content" />
              </template>
            </ChatBubble>
          </li>
        </template>
      </ol>
    </DialogContent>
  </Dialog>
</template>
