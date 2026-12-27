import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventSourceMessage, FetchEventSourceInit } from '@microsoft/fetch-event-source'
import { fetchEventSource } from '@microsoft/fetch-event-source'
import {
  STREAM_IDLE_TIMEOUT_MS,
  StreamError,
  StreamTimeoutError,
  useChatStream,
} from '../useChatStream'

vi.mock('@microsoft/fetch-event-source', () => ({ fetchEventSource: vi.fn<() => Promise<void>>() }))
vi.mock('@/api/client', () => ({
  API_BASE_URL: '/api/v1',
  apiClient: { get: vi.fn<() => Promise<unknown>>().mockResolvedValue({}) },
}))

const mockedFetch = vi.mocked(fetchEventSource)

/**
 * 模擬 fetchEventSource：把參數交給測試，被中止時正常結束（跟真的行為一樣）。
 * 也照真的行為處理錯誤：onmessage／onclose 丟出的錯誤交給 onerror，onerror 再丟出就 reject。
 */
function mockStream() {
  let init!: FetchEventSourceInit
  let finish!: () => void
  let fail!: (err: unknown) => void
  mockedFetch.mockImplementation((_url, options) => {
    init = options
    return new Promise<void>((resolve, reject) => {
      finish = resolve
      fail = reject
      options.signal?.addEventListener('abort', () => resolve())
    })
  })
  const guard = (run: () => void) => {
    try {
      run()
    } catch (err) {
      try {
        init.onerror?.(err)
      } catch (inner) {
        fail(inner)
      }
    }
  }
  return {
    send: (event: Partial<EventSourceMessage>) =>
      guard(() => init.onmessage?.({ id: '', event: '', data: '', ...event })),
    /** 伺服器把連線關掉 */
    close: () =>
      guard(() => {
        init.onclose?.()
        finish()
      }),
  }
}

describe('useChatStream 閒置逾時', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
    mockedFetch.mockReset()
  })
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reports a lost connection before done and clears the idle timer', async () => {
    mockedFetch.mockImplementationOnce(async (_url, options) => {
      options.onclose?.()
    })
    const { streamMessage, isStreaming } = useChatStream()
    await expect(
      streamMessage('session', 'answer', 'request', {
        onChunk: vi.fn<(chunk: string) => void>(),
      }),
    ).rejects.toMatchObject({ response: { status: 502 } })
    expect(isStreaming.value).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('超過上限都沒有事件就丟 StreamTimeoutError', async () => {
    mockStream()
    const { streamMessage, isStreaming } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', { onChunk: vi.fn<(c: string) => void>() })
    const settled = result.catch((err: unknown) => err)
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_TIMEOUT_MS)
    expect(await settled).toBeInstanceOf(StreamTimeoutError)
    expect(isStreaming.value).toBe(false)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('每收到事件就重新計時', async () => {
    const stream = mockStream()
    const onChunk = vi.fn<(c: string) => void>()
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', { onChunk })
    const settled = result.catch((err: unknown) => err)
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_TIMEOUT_MS - 1000)
    stream.send({ data: 'a' })
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_TIMEOUT_MS - 1000)
    stream.send({ data: 'b' })
    await vi.advanceTimersByTimeAsync(STREAM_IDLE_TIMEOUT_MS - 1000)
    expect(onChunk).toHaveBeenCalledTimes(2)
    // 還沒逾時（若沒有重新計時，第一次就會逾時）
    await vi.advanceTimersByTimeAsync(1000)
    expect(await settled).toBeInstanceOf(StreamTimeoutError)
  })

  it('收到 done 就正常結束並清掉計時器', async () => {
    const stream = mockStream()
    const onDone = vi.fn<(d: unknown) => void>()
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', {
      onChunk: vi.fn<(c: string) => void>(),
      onDone,
    })
    await vi.advanceTimersByTimeAsync(1000)
    stream.send({ event: 'done', data: JSON.stringify({ message_id: 'm1' }) })
    await expect(result).resolves.toBeUndefined()
    expect(onDone).toHaveBeenCalledOnce()
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('useChatStream 逐段回覆與錯誤事件', () => {
  beforeEach(() => {
    mockedFetch.mockReset()
  })

  it('一段一段接收文字，收到 done 才結束', async () => {
    const stream = mockStream()
    const chunks: string[] = []
    const onDone = vi.fn<(d: unknown) => void>()
    const { streamMessage, isStreaming } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', {
      onChunk: (c) => {
        chunks.push(c)
      },
      onDone,
    })
    stream.send({ data: '如果' })
    stream.send({ data: '條件改變\n' })
    expect(chunks).toEqual(['如果', '條件改變\n'])
    expect(isStreaming.value).toBe(true)
    stream.send({ event: 'done', data: JSON.stringify({ message_id: 'm1' }) })
    await expect(result).resolves.toBeUndefined()
    expect(onDone).toHaveBeenCalledOnce()
    expect(isStreaming.value).toBe(false)
  })

  it('error 事件丟出 StreamError（帶後端的 status 和 detail），不當成回覆文字', async () => {
    const stream = mockStream()
    const onChunk = vi.fn<(c: string) => void>()
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', { onChunk })
    stream.send({ data: '一半的回覆' })
    stream.send({
      event: 'error',
      data: JSON.stringify({ status: 409, detail: 'Dialogue changed while replying' }),
    })
    const err = await result.catch((e: unknown) => e)
    expect(err).toBeInstanceOf(StreamError)
    expect((err as StreamError).response).toEqual({
      status: 409,
      data: { detail: 'Dialogue changed while replying' },
    })
    expect(onChunk).toHaveBeenCalledTimes(1)
  })

  it('error 事件內容壞掉時當成 500', async () => {
    const stream = mockStream()
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', { onChunk: vi.fn<(c: string) => void>() })
    stream.send({ event: 'error', data: 'not json' })
    const err = await result.catch((e: unknown) => e)
    expect((err as StreamError).response?.status).toBe(500)
  })

  it('不認得的具名事件不會加進回覆', async () => {
    const stream = mockStream()
    const onChunk = vi.fn<(c: string) => void>()
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', { onChunk })
    stream.send({ event: 'ping', data: '{}' })
    stream.send({ data: 'ok' })
    stream.send({ event: 'done', data: JSON.stringify({ message_id: 'm1' }) })
    await result
    expect(onChunk.mock.calls).toEqual([['ok']])
  })
})

describe('useChatStream 進度事件', () => {
  beforeEach(() => {
    mockedFetch.mockReset()
  })

  it('progress 事件交給 onProgress，不當成回覆文字；不認得的階段忽略', async () => {
    const stream = mockStream()
    const onChunk = vi.fn<(c: string) => void>()
    const stages: string[] = []
    const { streamMessage } = useChatStream()
    const result = streamMessage('s1', 'hi', 'r1', {
      onChunk,
      onProgress: (stage) => {
        stages.push(stage)
      },
    })
    stream.send({ event: 'progress', data: JSON.stringify({ stage: 'understanding' }) })
    stream.send({ event: 'progress', data: JSON.stringify({ stage: 'analyzing' }) })
    stream.send({ event: 'progress', data: JSON.stringify({ stage: 'something-new' }) })
    stream.send({ event: 'progress', data: 'not json' })
    stream.send({ event: 'progress', data: JSON.stringify({ stage: 'planning' }) })
    stream.send({ data: '文字' })
    stream.send({ event: 'done', data: JSON.stringify({ message_id: 'm1' }) })
    await result
    expect(stages).toEqual(['understanding', 'analyzing', 'planning'])
    expect(onChunk.mock.calls).toEqual([['文字']])
  })
})
