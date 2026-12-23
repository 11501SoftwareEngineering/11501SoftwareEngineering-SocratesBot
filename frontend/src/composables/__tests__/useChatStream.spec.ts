import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventSourceMessage, FetchEventSourceInit } from '@microsoft/fetch-event-source'
import { fetchEventSource } from '@microsoft/fetch-event-source'
import { STREAM_IDLE_TIMEOUT_MS, StreamTimeoutError, useChatStream } from '../useChatStream'

vi.mock('@microsoft/fetch-event-source', () => ({ fetchEventSource: vi.fn<() => Promise<void>>() }))
vi.mock('@/api/client', () => ({
  API_BASE_URL: '/api/v1',
  apiClient: { get: vi.fn<() => Promise<unknown>>().mockResolvedValue({}) },
}))

const mockedFetch = vi.mocked(fetchEventSource)

/** 模擬 fetchEventSource：把參數交給測試，被中止時正常結束（跟真的行為一樣） */
function mockStream() {
  let init!: FetchEventSourceInit
  mockedFetch.mockImplementation((_url, options) => {
    init = options
    return new Promise<void>((resolve) => {
      options.signal?.addEventListener('abort', () => resolve())
    })
  })
  return {
    send: (event: Partial<EventSourceMessage>) =>
      init.onmessage?.({ id: '', event: '', data: '', ...event }),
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
