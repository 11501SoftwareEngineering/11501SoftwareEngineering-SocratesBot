import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia, setActivePinia } from 'pinia'
import { coursesApi, type CourseTopics } from '@/api/courses'
import { sessionsApi, type SessionMessages } from '@/api/sessions'
import type { StreamDone, StreamHandlers } from '@/composables/useChatStream'
import { ENDING_DELAY_MS, TRANSITION_AT_MS, useDialogueSession } from '../useDialogueSession'

const { streamMessage } = vi.hoisted(() => ({
  streamMessage:
    vi.fn<
      (
        sessionId: string,
        content: string,
        requestId: string,
        handlers: StreamHandlers,
      ) => Promise<void>
    >(),
}))

const { playEndingTransition } = vi.hoisted(() => ({
  playEndingTransition: vi.fn<(onCovered: () => void) => void>(),
}))
vi.mock('@/composables/useEndingTransition', () => ({ playEndingTransition }))

vi.mock('@/composables/useChatStream', async () => {
  const { ref } = await import('vue')
  return { useChatStream: () => ({ isStreaming: ref(false), streamMessage }) }
})

vi.mock('@/api/courses', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/courses')>()
  return {
    ...actual,
    coursesApi: { ...actual.coursesApi, topics: vi.fn<(typeof actual.coursesApi)['topics']>() },
  }
})

vi.mock('@/api/sessions', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/sessions')>()
  type Api = typeof actual.sessionsApi
  return {
    ...actual,
    sessionsApi: {
      create: vi.fn<Api['create']>(),
      messages: vi.fn<Api['messages']>(),
      end: vi.fn<Api['end']>(),
      report: vi.fn<Api['report']>(),
      startReport: vi.fn<Api['startReport']>(),
    },
  }
})

function courseWith(sessionId: string | null): CourseTopics {
  return {
    course_id: 'course-1',
    name: '公民思辨',
    invite_code: 'CLASS234',
    my_role: 'student',
    my_permissions: [],
    topics: [
      {
        topic_id: 't1',
        title: '什麼是勇敢？',
        description: '',
        topic_status: 'conversation',
        age_band: '13-15',
        max_turns: 5,
        session_status: sessionId ? 'IN_PROGRESS' : null,
        session_id: sessionId,
      },
    ],
  }
}

function history(overrides: Partial<SessionMessages> = {}): SessionMessages {
  return {
    messages: [
      {
        message_id: 'm1',
        sender: 'ai',
        content: '你覺得勇敢是什麼？',
        created_at: '2026-12-01T00:00:00Z',
      },
    ],
    session_status: 'open',
    max_turns: 5,
    completed_turns: 0,
    goal_reached: false,
    awaiting_end_consent: false,
    can_finish_early: false,
    ending_reason: null,
    ...overrides,
  }
}

function done(overrides: Partial<StreamDone> = {}): StreamDone {
  return {
    message_id: 'm-reply',
    completed_turns: 1,
    is_completed: false,
    awaiting_end_consent: false,
    session_status: 'open',
    can_finish_early: false,
    ending_reason: null,
    ...overrides,
  }
}

describe('useDialogueSession', () => {
  let router: Router
  let wrapper: VueWrapper | undefined
  let dialogue: ReturnType<typeof useDialogueSession>
  const onBeforeSend = vi.fn<() => void>()
  const instantReply = vi.fn<() => boolean>(() => false)

  async function setup() {
    const stub = { template: '<div />' }
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/student/courses/:courseId/topics/:topicId',
          name: 'StudentChat',
          component: stub,
        },
        {
          path: '/student/courses/:courseId/sessions/:sessionId/result/:tab?',
          name: 'StudentReport',
          component: stub,
        },
      ],
    })
    await router.push('/student/courses/course-1/topics/t1')
    await router.isReady()
    const Harness = defineComponent({
      setup() {
        dialogue = useDialogueSession({
          courseId: 'course-1',
          topicId: 't1',
          onBeforeSend,
          instantReply,
        })
        return () => h('div')
      },
    })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(Harness, {
      global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
    })
    await flushPromises()
  }

  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    vi.mocked(coursesApi.topics).mockResolvedValue(courseWith('s1'))
    vi.mocked(sessionsApi.messages).mockResolvedValue(history())
    vi.mocked(sessionsApi.startReport).mockResolvedValue({ report_status: 'pending' } as never)
  })

  afterEach(() => {
    wrapper?.unmount()
    wrapper = undefined
    vi.clearAllMocks()
    vi.useRealTimers()
  })

  it('讀出歷史訊息和剩餘回合', async () => {
    vi.mocked(sessionsApi.messages).mockResolvedValue(history({ completed_turns: 2 }))
    await setup()
    expect(sessionsApi.create).not.toHaveBeenCalled()
    expect(dialogue.sessionId.value).toBe('s1')
    expect(dialogue.loading.value).toBe(false)
    expect(dialogue.messages.value).toHaveLength(1)
    expect(dialogue.remaining.value).toBe(3)
    expect(dialogue.showFinishButton.value).toBe(false)
  })

  it('開場翻譯失敗：不當成一般錯誤，可以改看原文，再試一次會重新翻譯', async () => {
    const { AxiosError } = await import('axios')
    vi.mocked(sessionsApi.messages).mockRejectedValueOnce(
      new AxiosError('bad gateway', 'ERR_BAD_RESPONSE', undefined, undefined, {
        status: 502,
      } as never),
    )
    await setup()
    expect(sessionsApi.messages).toHaveBeenLastCalledWith('s1', { original: false })
    expect(dialogue.translationFailed.value).toBe(true)

    dialogue.loadOriginal()
    await flushPromises()
    expect(sessionsApi.messages).toHaveBeenLastCalledWith('s1', { original: true })
    expect(dialogue.translationFailed.value).toBe(false)
    expect(dialogue.showingOriginal.value).toBe(true)
    expect(dialogue.messages.value).toHaveLength(1)

    dialogue.retryTranslation()
    await flushPromises()
    expect(sessionsApi.messages).toHaveBeenLastCalledWith('s1', { original: false })
    expect(dialogue.showingOriginal.value).toBe(false)
  })

  it('第一次進入題目時建立 Session', async () => {
    vi.mocked(coursesApi.topics).mockResolvedValue(courseWith(null))
    vi.mocked(sessionsApi.create).mockResolvedValue({
      session_id: 's-new',
      topic_id: 't1',
      session_status: 'open',
    })
    await setup()
    expect(sessionsApi.create).toHaveBeenCalledWith('t1')
    expect(dialogue.sessionId.value).toBe('s-new')
  })

  it('送出：先顯示自己的回答，AI 回覆逐段接上，回合數照 done 更新', async () => {
    await setup()
    let midStream: unknown
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      handlers.onChunk('那如果')
      // 還在串流：文字已經出現，但還沒收完（朗讀按鈕先不顯示）
      midStream = { ...dialogue.messages.value[2] }
      handlers.onChunk('不害怕呢？')
      handlers.onDone?.(done({ completed_turns: 1 }))
    })
    dialogue.draft.value = '不怕危險'
    await dialogue.send('不怕危險')
    expect(onBeforeSend).toHaveBeenCalledOnce()
    expect(dialogue.draft.value).toBe('')
    expect(midStream).toMatchObject({ content: '那如果', pending: false, streaming: true })
    const [, mine, reply] = dialogue.messages.value
    expect(mine).toMatchObject({ sender: 'student', content: '不怕危險' })
    expect(reply).toMatchObject({
      sender: 'ai',
      content: '那如果不害怕呢？',
      pending: false,
      streaming: false,
    })
    expect(reply!.message_id).toBe('m-reply')
    expect(dialogue.remaining.value).toBe(4)
  })

  it('還沒有文字時顯示後端回報的階段，出現文字後就拿掉', async () => {
    await setup()
    const seen: unknown[] = []
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      const reply = () => {
        const { pending, progress, content } = dialogue.messages.value[2]!
        return { pending, progress, content }
      }
      seen.push(reply())
      handlers.onProgress?.('understanding')
      seen.push(reply())
      handlers.onProgress?.('planning')
      seen.push(reply())
      handlers.onChunk('那如果')
      seen.push(reply())
      handlers.onDone?.(done({ completed_turns: 1 }))
    })
    await dialogue.send('不怕危險')
    expect(seen).toMatchObject([
      { pending: true, progress: undefined },
      { pending: true, progress: 'understanding' },
      { pending: true, progress: 'planning' },
      { pending: false, progress: undefined, content: '那如果' },
    ])
  })

  it('有動畫時：文字一個字一個字打出來，打完才算回覆結束', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
    )
    await setup()
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] })
    const full = '如果複製品和原主同時存在，你會怎麼區分他們？'
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      handlers.onChunk(full)
      handlers.onDone?.(
        done({ completed_turns: 1, awaiting_end_consent: true, can_finish_early: true }),
      )
    })
    const sending = dialogue.send('不怕危險')
    await flushPromises()
    const reply = dialogue.messages.value[2]!
    // 這一回合的結果（回合數）也等字打完才更新
    expect(dialogue.remaining.value).not.toBe(4)
    // 串流已經結束，但字還沒打完：還算回覆中，達成目標視窗先不跳出
    expect(reply.content.length).toBeGreaterThan(0)
    expect(reply.content.length).toBeLessThan(full.length)
    expect(full.startsWith(reply.content)).toBe(true)
    expect(reply.streaming).toBe(true)
    expect(dialogue.isStreaming.value).toBe(true)
    expect(dialogue.consentOpen.value).toBe(false)

    await vi.advanceTimersByTimeAsync(5000)
    await sending
    expect(reply.content).toBe(full)
    expect(reply.streaming).toBe(false)
    expect(dialogue.isStreaming.value).toBe(false)
    expect(dialogue.remaining.value).toBe(4)
    await flushPromises()
    expect(dialogue.consentOpen.value).toBe(true)
    vi.unstubAllGlobals()
  })

  it('沉浸模式（instantReply）：收到就整段給字幕，不會打兩次字', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
    )
    instantReply.mockReturnValueOnce(true)
    await setup()
    const full = '如果複製品和原主同時存在，你會怎麼區分他們？'
    let finish!: () => void
    streamMessage.mockImplementation((_s, _c, _r, handlers) => {
      handlers.onChunk(full)
      return new Promise<void>((resolve) => (finish = resolve))
    })
    const sending = dialogue.send('不怕危險')
    await flushPromises()
    expect(dialogue.messages.value[2]!.content).toBe(full)
    finish()
    await sending
    vi.unstubAllGlobals()
  })

  it('送出失敗：拿掉這一輪、文字放回輸入框，重送用同一個 request_id', async () => {
    await setup()
    streamMessage.mockRejectedValueOnce(new Error('network'))
    await dialogue.send('不怕危險')
    expect(dialogue.messages.value).toHaveLength(1)
    expect(dialogue.draft.value).toBe('不怕危險')
    expect(dialogue.sendError.value).not.toBe('')

    streamMessage.mockResolvedValueOnce()
    await dialogue.send('不怕危險')
    const firstId = streamMessage.mock.calls[0]![2]
    expect(streamMessage.mock.calls[1]![2]).toBe(firstId)
    expect(dialogue.sendError.value).toBe('')
  })

  /** 送出最後一個回答，後端回覆回合用完（ended）；計時器換成假的，由測試自己推進 */
  async function answerLastTurn() {
    await setup()
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      handlers.onChunk('謝謝你的回答。')
      handlers.onDone?.(
        done({ completed_turns: 5, session_status: 'ended', ending_reason: 'turn_limit' }),
      )
    })
    await dialogue.send('最後一個回答')
  }

  it('回合用完：顯示結束分隔線，3 秒後跳到個人報告頁', async () => {
    await answerLastTurn()
    expect(dialogue.finished.value).toBe(true)
    expect(dialogue.ending.value).toBe(true)
    expect(dialogue.endingText.value).toContain('回合')
    expect(sessionsApi.startReport).toHaveBeenCalledWith('s1')
    expect(router.currentRoute.value.name).toBe('StudentChat')

    vi.advanceTimersByTime(ENDING_DELAY_MS)
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('StudentReport')
    expect(router.currentRoute.value.params).toMatchObject({ sessionId: 's1', tab: 'personal' })
  })

  it('有動畫時：結束分隔線停一下後播轉場，畫面蓋滿才換到報告頁', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => { matches: boolean }>(() => ({ matches: false })),
    )
    await answerLastTurn()
    expect(dialogue.ending.value).toBe(true)
    vi.advanceTimersByTime(TRANSITION_AT_MS - 1)
    expect(playEndingTransition).not.toHaveBeenCalled()
    vi.advanceTimersByTime(1)
    expect(playEndingTransition).toHaveBeenCalledOnce()
    expect(router.currentRoute.value.name).toBe('StudentChat')

    playEndingTransition.mock.calls[0]![0]()
    await flushPromises()
    expect(router.currentRoute.value.name).toBe('StudentReport')
    vi.unstubAllGlobals()
  })

  it('打開已經結束的對話：直接到報告頁', async () => {
    vi.mocked(sessionsApi.messages).mockResolvedValue(
      history({ session_status: 'completed', ending_reason: 'goal_reached' }),
    )
    await setup()
    expect(dialogue.ending.value).toBe(false)
    expect(router.currentRoute.value.name).toBe('StudentReport')
    expect(playEndingTransition).not.toHaveBeenCalled()
  })

  it('達成目標：跳出視窗；關掉視窗等於繼續，之後不再自動跳出', async () => {
    vi.mocked(sessionsApi.messages).mockResolvedValue(
      history({
        completed_turns: 3,
        goal_reached: true,
        awaiting_end_consent: true,
        can_finish_early: true,
      }),
    )
    vi.mocked(sessionsApi.end).mockResolvedValue({
      session_id: 's1',
      session_status: 'open',
      message: 'ok',
      can_finish_early: true,
    })
    await setup()
    expect(dialogue.consentOpen.value).toBe(true)
    expect(dialogue.showFinishButton.value).toBe(true)

    dialogue.consentOpen.value = false
    await flushPromises()
    expect(sessionsApi.end).toHaveBeenCalledWith('s1', 'continue')
    expect(localStorage.getItem('chat:consent-declined:s1')).toBe('1')
  })

  it('四項已有證據但未確認目標時：先確認，送 finish 後開始結束流程', async () => {
    vi.mocked(sessionsApi.messages).mockResolvedValue(
      history({ completed_turns: 3, can_finish_early: true }),
    )
    vi.mocked(sessionsApi.end).mockResolvedValue({
      session_id: 's1',
      session_status: 'ended',
      message: 'ok',
      ending_reason: 'student_requested_stop',
    })
    await setup()
    expect(dialogue.showFinishButton.value).toBe(true)
    dialogue.onFinishButton()
    expect(dialogue.finishOpen.value).toBe(true)
    expect(dialogue.consentOpen.value).toBe(false)

    dialogue.finishEarly.mutate()
    await flushPromises()
    expect(sessionsApi.end).toHaveBeenCalledWith('s1', 'finish')
    expect(dialogue.finishOpen.value).toBe(false)
    expect(dialogue.ending.value).toBe(true)
  })
  it.each([false, true])('回答滿三次但四項未齊：歷史 goal=%s 也不顯示或彈出結束', async (goal) => {
    vi.mocked(sessionsApi.messages).mockResolvedValue(
      history({
        completed_turns: 3,
        goal_reached: goal,
        awaiting_end_consent: true,
        can_finish_early: false,
      }),
    )
    await setup()
    expect(dialogue.showFinishButton.value).toBe(false)
    expect(dialogue.consentOpen.value).toBe(false)
    dialogue.onFinishButton()
    expect(dialogue.finishOpen.value).toBe(false)
    expect(dialogue.consentOpen.value).toBe(false)
    expect(sessionsApi.end).not.toHaveBeenCalled()
  })
  it('本輪 SSE 判定四項齊全後才開放結束；失去資格時關閉既有視窗', async () => {
    await setup()
    expect(dialogue.showFinishButton.value).toBe(false)
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      handlers.onDone?.(
        done({
          completed_turns: 3,
          can_finish_early: true,
          goal_reached: true,
          awaiting_end_consent: true,
        }),
      )
    })
    await dialogue.send('根據剛才的反例，我會限定原本的主張。')
    await flushPromises()
    expect(dialogue.showFinishButton.value).toBe(true)
    expect(dialogue.consentOpen.value).toBe(true)
    streamMessage.mockImplementation(async (_s, _c, _r, handlers) => {
      handlers.onDone?.(
        done({
          completed_turns: 4,
          can_finish_early: false,
          goal_reached: true,
          awaiting_end_consent: true,
        }),
      )
    })
    await dialogue.send('再想一想。')
    await flushPromises()
    expect(dialogue.showFinishButton.value).toBe(false)
    expect(dialogue.consentOpen.value).toBe(false)
    expect(sessionsApi.end).not.toHaveBeenCalled()
    expect(localStorage.getItem('chat:consent-declined:s1')).toBeNull()
  })
})
