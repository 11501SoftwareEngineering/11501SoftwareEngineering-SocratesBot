import { describe, expect, it, vi, beforeEach } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import SummaryDiscussionPanel from '../perspective/SummaryDiscussionPanel.vue'
import { summariesApi } from '@/api/summaries'

vi.mock('@/api/summaries', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api/summaries')>()),
  summariesApi: {
    discuss: vi.fn<(typeof import('@/api/summaries'))['summariesApi']['discuss']>(),
  },
}))

function mountPanel(props: Partial<InstanceType<typeof SummaryDiscussionPanel>['$props']> = {}) {
  const queryClient = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return mount(SummaryDiscussionPanel, {
    props: {
      topicId: 't1',
      preparing: false,
      failed: false,
      regrouping: false,
      ...props,
    },
    global: { plugins: [[VueQueryPlugin, { queryClient }]] },
  })
}

async function send(wrapper: VueWrapper, text: string) {
  await wrapper.find('textarea').setValue(text)
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

const regroupButton = (wrapper: VueWrapper) =>
  wrapper.findAll('button').find((b) => b.text().includes('依此重新分類'))

describe('SummaryDiscussionPanel（#307 與 AI 討論分類）', () => {
  beforeEach(() => vi.mocked(summariesApi.discuss).mockReset())

  it('每次送出整段對話；AI 給出分類方式後才能重新分類，完成時提示', async () => {
    vi.mocked(summariesApi.discuss)
      .mockResolvedValueOnce({ version: 2, reply: '目前分成兩組。', regroup_instruction: null })
      .mockResolvedValueOnce({
        version: 2,
        reply: '可以，兩組的理由很接近。',
        regroup_instruction: '把兩組合併成一組',
      })
    const wrapper = mountPanel()

    await send(wrapper, '為什麼這樣分？')
    expect(wrapper.text()).toContain('目前分成兩組。')
    expect(regroupButton(wrapper)).toBeUndefined()

    await send(wrapper, '請合併')
    expect(vi.mocked(summariesApi.discuss).mock.calls[1]).toEqual([
      't1',
      [
        { role: 'teacher', content: '為什麼這樣分？' },
        { role: 'assistant', content: '目前分成兩組。' },
        { role: 'teacher', content: '請合併' },
      ],
    ])
    expect(wrapper.text()).toContain('把兩組合併成一組')

    await regroupButton(wrapper)!.trigger('click')
    expect(wrapper.emitted('regroup')).toEqual([['把兩組合併成一組']])

    // 送出 → 背景重新分類 → 完成後取代草稿
    await wrapper.setProps({ regrouping: true })
    await wrapper.setProps({ regrouping: false, preparing: true })
    expect(wrapper.find('textarea').attributes('disabled')).toBeDefined()
    expect(wrapper.text()).not.toContain('已依照討論結果更新草稿')
    await wrapper.setProps({ preparing: false })
    expect(wrapper.text()).toContain('已依照討論結果更新草稿。')
    expect(regroupButton(wrapper)).toBeUndefined()
  })

  it('建議卡片附在 AI 回覆下面；有新的建議時，只有最新的一張可以按', async () => {
    vi.mocked(summariesApi.discuss)
      .mockResolvedValueOnce({ version: 2, reply: '可以合併。', regroup_instruction: '合併兩組' })
      .mockResolvedValueOnce({
        version: 2,
        reply: '也可以改名。',
        regroup_instruction: '把兩組改名',
      })
    const wrapper = mountPanel()

    await send(wrapper, '請合併')
    await send(wrapper, '還是改名就好')

    expect(wrapper.findAll('button').filter((b) => b.text().includes('依此重新分類'))).toHaveLength(
      1,
    )
    expect(wrapper.text()).toContain('已有較新的建議')
    await regroupButton(wrapper)!.trigger('click')
    expect(wrapper.emitted('regroup')).toEqual([['把兩組改名']])
    expect(wrapper.text()).toContain('已送出重新分類')
  })

  it('AI 回覆失敗：訊息放回輸入框，顯示錯誤', async () => {
    vi.mocked(summariesApi.discuss).mockRejectedValueOnce(new Error('boom'))
    const wrapper = mountPanel()

    await send(wrapper, '為什麼這樣分？')

    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('為什麼這樣分？')
    expect(wrapper.text()).toContain('AI 暫時無法回覆，請稍後再試')
  })

  it('重新分類失敗時提示可以重試', async () => {
    vi.mocked(summariesApi.discuss).mockResolvedValueOnce({
      version: 2,
      reply: '好。',
      regroup_instruction: '依理由重新分組',
    })
    const wrapper = mountPanel()
    await send(wrapper, '改成依理由分')
    await regroupButton(wrapper)!.trigger('click')

    await wrapper.setProps({ preparing: true })
    await wrapper.setProps({ preparing: false, failed: true })

    expect(wrapper.text()).toContain('重新分類失敗')
    expect(regroupButton(wrapper)).toBeDefined()

    // 連送出都失敗（沒有開始整理）也一樣可以重試
    await regroupButton(wrapper)!.trigger('click')
    await wrapper.setProps({ regrouping: true, failed: false })
    await wrapper.setProps({ regrouping: false })
    expect(wrapper.text().match(/重新分類失敗/g)).toHaveLength(2)
    expect(regroupButton(wrapper)).toBeDefined()
  })
})
