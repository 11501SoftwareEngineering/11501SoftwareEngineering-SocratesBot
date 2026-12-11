import { fetchEventSource } from '@microsoft/fetch-event-source'
import { expect, it, vi } from 'vitest'
import { useChatStream } from '../useChatStream'

vi.mock('@microsoft/fetch-event-source', () => ({
  fetchEventSource: vi.fn<typeof fetchEventSource>(),
}))

it('reports a lost connection when the stream closes before done', async () => {
  vi.mocked(fetchEventSource).mockImplementationOnce(async (_url, options) => {
    options.onclose?.()
  })
  const { streamMessage, isStreaming } = useChatStream()
  await expect(
    streamMessage('session', 'answer', 'request', { onChunk: vi.fn<(chunk: string) => void>() }),
  ).rejects.toMatchObject({ response: { status: 502 } })
  expect(isStreaming.value).toBe(false)
})
