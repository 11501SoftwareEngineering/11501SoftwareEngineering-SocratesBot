import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { sessionKeys, sessionsApi, type SessionMessages } from '@/api/sessions'
import ChatInput from '@/components/common/ChatInput.vue'
import type { StreamDone, useChatStream } from '@/composables/useChatStream'
import type { Router } from 'vue-router'
import ChatView from '../ChatView.vue'

const stream = vi.hoisted(() => vi.fn<ReturnType<typeof useChatStream>['streamMessage']>())
vi.mock('@/api/sessions', async (original) => ({
  ...(await original<typeof import('@/api/sessions')>()),
  sessionsApi: { messages: vi.fn<typeof sessionsApi.messages>() },
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { courseId: 'c1', topicId: 't1' } }),
  useRouter: () => ({ replace: vi.fn<Router['replace']>() }),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({}) }))
vi.mock('@/composables/useCourse', () => ({
  useCourseTopics: () => ({
    data: { value: { name: 'Course', topics: [{ topic_id: 't1', session_id: 's1' }] } },
  }),
}))
vi.mock('@/composables/useChatStream', async (original) => {
  const { ref } = await import('vue')
  return {
    ...(await original<typeof import('@/composables/useChatStream')>()),
    useChatStream: () => ({ isStreaming: ref(false), streamMessage: stream }),
  }
})

const history = {
  messages: [{ message_id: 'opening', sender: 'ai', content: 'Opening?', created_at: '' }],
  max_turns: 10,
  completed_turns: 0,
  session_status: 'open',
  goal_reached: false,
  awaiting_end_consent: false,
} satisfies SessionMessages

const done: StreamDone = {
  message_id: 'reply',
  completed_turns: 1,
  is_completed: false,
  awaiting_end_consent: false,
}

async function openChat() {
  HTMLElement.prototype.scrollIntoView = vi.fn<HTMLElement['scrollIntoView']>()
  const client = new QueryClient()
  vi.mocked(sessionsApi.messages).mockResolvedValue(history)
  const view = mount(ChatView, {
    global: {
      plugins: [[VueQueryPlugin, { queryClient: client }]],
      stubs: { PageTitle: true, ConfirmDialog: true, SpeakButton: true, ChatInput: true },
    },
  })
  await flushPromises()
  return { client, view, input: view.getComponent(ChatInput) }
}

afterEach(() => vi.clearAllMocks())

it('keeps the first answer visible when stale history arrives during and after sending', async () => {
  const { client, view, input } = await openChat()
  let finish!: () => void
  stream.mockImplementation(
    (_session, _text, _id, handlers) =>
      new Promise<void>((resolve) => {
        finish = () => {
          handlers.onChunk('Follow-up?')
          handlers.onDone?.(done)
          resolve()
        }
      }),
  )
  input.vm.$emit('send', 'My first answer')
  await flushPromises()
  client.setQueryData(sessionKeys.messages('s1'), {
    ...history,
    messages: [{ ...history.messages[0], content: 'Re-fetched opening?' }],
  })
  await flushPromises()
  expect(view.text()).toContain('My first answer')
  finish()
  await flushPromises()
  client.setQueryData(sessionKeys.messages('s1'), history)
  await flushPromises()
  expect(view.text()).toContain('My first answer')
  expect(view.text()).toContain('Follow-up?')
  view.unmount()
})

it('shows the saved exchange when a 502 arrives after the server committed it', async () => {
  const { view, input } = await openChat()
  vi.mocked(sessionsApi.messages).mockResolvedValueOnce({
    ...history,
    completed_turns: 1,
    messages: [
      ...history.messages,
      { message_id: 'saved-student', sender: 'student', content: 'Saved answer', created_at: '' },
      { message_id: 'saved-reply', sender: 'ai', content: 'Saved reply', created_at: '' },
    ],
  })
  const { StreamError } = await import('@/composables/useChatStream')
  stream.mockRejectedValueOnce(new StreamError(502, {}))
  input.vm.$emit('send', 'Saved answer')
  await flushPromises()
  expect(view.text().match(/Saved answer/g)).toHaveLength(1)
  expect(view.text()).toContain('Saved reply')
  expect(input.props('modelValue')).toBe('')
  expect(stream).toHaveBeenCalledTimes(1)
  view.unmount()
})

it('holds the send button during 502 recovery and reuses the same request ID', async () => {
  const { view, input } = await openChat()
  let recover!: (data: SessionMessages) => void
  vi.mocked(sessionsApi.messages).mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        recover = resolve
      }),
  )
  const { StreamError } = await import('@/composables/useChatStream')
  stream.mockRejectedValueOnce(new StreamError(502, {}))
  stream.mockImplementationOnce(async (_session, _text, _id, handlers) => {
    handlers.onChunk('Recovered reply')
    handlers.onDone?.(done)
  })
  input.vm.$emit('send', 'Retry this')
  await flushPromises()
  expect(input.props('sending')).toBe(true)
  input.vm.$emit('send', 'Retry this')
  expect(stream).toHaveBeenCalledTimes(1)
  recover(history)
  await flushPromises()
  expect(input.props('modelValue')).toBe('Retry this')
  input.vm.$emit('send', 'Retry this')
  await flushPromises()
  expect(stream.mock.calls[1]?.[2]).toBe(stream.mock.calls[0]?.[2])
  expect(view.text().match(/Retry this/g)).toHaveLength(1)
  view.unmount()
})
