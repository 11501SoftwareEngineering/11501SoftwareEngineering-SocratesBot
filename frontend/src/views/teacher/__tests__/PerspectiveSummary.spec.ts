import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { coursesApi } from '@/api/courses'
import { summariesApi, type ClassSummary, type TeacherSummaryResponse } from '@/api/summaries'
import { topicsApi } from '@/api/topics'
import AppSelect from '@/components/form/AppSelect.vue'
import DonutChart from '@/components/report/DonutChart.vue'
import GroupCard from '@/components/report/GroupCard.vue'
import StudentReportsTab from '../perspective/StudentReportsTab.vue'
import SummaryDiscussionPanel from '../perspective/SummaryDiscussionPanel.vue'
import PerspectiveView from '../PerspectiveView.vue'

const summaryOf = (version: number, overview: string, extra: Partial<ClassSummary> = {}) => ({
  summary_id: `s${version}`,
  version,
  summary_status: 'draft' as const,
  overview,
  viewpoint_summary: '總結',
  denominator: 2,
  groups: [],
  ungrouped_report_ids: [],
  ...extra,
})

/** 後端目前的狀態；測試直接改它，再等輪詢讀到 */
let server: TeacherSummaryResponse
/** 用版本號讀取的內容 */
let stored: Record<number, ClassSummary> = {}
let processing = 0
let wrapper: VueWrapper

async function open(path = '/c1/t1') {
  vi.spyOn(coursesApi, 'topics').mockResolvedValue({
    name: 'c',
    my_role: 'teacher',
    my_permissions: [],
    topics: [
      { topic_id: 't1', title: '題目', topic_status: 'summary' },
      { topic_id: 't2', title: '另一題', topic_status: 'summary' },
    ],
  } as never)
  vi.spyOn(coursesApi, 'get').mockResolvedValue({
    my_role: 'teacher',
    ai_key_configured: true,
  } as never)
  vi.spyOn(topicsApi, 'getSetup').mockRejectedValue(new Error('unused'))
  vi.spyOn(summariesApi, 'get').mockImplementation(async (_topicId, version) => ({
    ...server,
    summary: version ? stored[version]! : server.summary,
  }))
  vi.spyOn(summariesApi, 'reports').mockImplementation(
    async () =>
      ({
        class_size: 2,
        completed_count: 2,
        ready_count: 2 - processing,
        processing_count: processing,
        failed_count: 0,
        reports: [],
      }) as never,
  )
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/:courseId/:topicId', component: PerspectiveView },
      { path: '/', name: 'TeacherCourses', component: { template: '<div />' } },
    ],
  })
  await router.push(path)
  wrapper = mount(PerspectiveView, {
    attachTo: document.body,
    global: {
      plugins: [
        [
          VueQueryPlugin,
          { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
        ],
        router,
        createPinia(),
      ],
      stubs: {
        PageTitle: true,
        RouterLink: true,
        DonutChart: true,
        MarkdownEditor: true,
        ConfirmDialog: {
          props: ['open', 'title', 'description', 'error'],
          emits: ['confirm', 'update:open'],
          template:
            '<div v-if="open" data-dialog>{{ title }}{{ description }}<slot />{{ error }}<button data-confirm @click="$emit(\'confirm\')" /></div>',
        },
      },
    },
  })
  await flushPromises()
  return router
}

const button = (label: string) => wrapper.findAll('button').find((b) => b.text().includes(label))
async function click(label: string) {
  const found = button(label)
  if (!found) throw new Error(`沒有「${label}」按鈕`)
  await found.trigger('click')
  await flushPromises()
}
async function confirm() {
  await wrapper.get('[data-confirm]').trigger('click')
  await flushPromises()
}
async function poll() {
  await vi.advanceTimersByTimeAsync(3000)
  await flushPromises()
}

/** jsdom 沒有 matchMedia；預設用大螢幕 */
const setScreen = (wide: boolean) =>
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: wide && query.includes('min-width: 1024px'),
    addEventListener: () => {},
    removeEventListener: () => {},
  }))

beforeEach(() => {
  setScreen(true)
  vi.useFakeTimers()
  processing = 0
  stored = {}
  server = {
    topic_status: 'summary',
    published_version: null,
    published_versions: [],
    summary: summaryOf(1, '第一份草稿'),
    preparation_status: 'ready',
  }
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function mockGenerate() {
  return vi.spyOn(summariesApi, 'generate').mockImplementation(async () => {
    server = { ...server, preparation_status: 'pending' }
    // 跟後端一樣：回應裡沒有摘要
    return { ...server, summary: null }
  })
}

/** 在 AI 討論按「依此重新分類」 */
async function regroup() {
  wrapper.getComponent(SummaryDiscussionPanel).vm.$emit('regroup', '合併第 2、3 組')
  await flushPromises()
}

describe('依 AI 討論重新整理摘要', () => {
  it('進度和完成通知在分頁下面、草稿上面，只出現一次', async () => {
    mockGenerate()
    await open()
    const expectBetween = (notice: string) => {
      const text = wrapper.text()
      expect(text.split(notice)).toHaveLength(2)
      expect(text.indexOf(notice)).toBeGreaterThan(text.indexOf('學生報告'))
      expect(text.indexOf(notice)).toBeLessThan(text.indexOf('全班觀點分布'))
    }
    await regroup()
    expectBetween('AI 正在重新產生全班摘要')
    server = { ...server, preparation_status: 'ready' }
    await poll()
    expectBetween('新的草稿已經產生好了')
  })

  it('整理中草稿留著但不能改；完成後換成新的草稿並通知', async () => {
    const generate = mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await regroup()
    expect(generate).toHaveBeenCalledWith('t1', '合併第 2、3 組')
    expect(wrapper.text()).toContain('AI 正在重新產生全班摘要')
    expect(wrapper.text()).toContain('還沒儲存的文字')
    expect(wrapper.find('section textarea[maxlength="8000"]:not(:disabled)').exists()).toBe(false)
    expect(button('發布摘要')!.element.disabled).toBe(true)
    expect(wrapper.text()).not.toContain('新的草稿已經產生好了')

    server = { ...server, summary: summaryOf(1, '第二份草稿'), preparation_status: 'ready' }
    await poll()
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    expect(wrapper.text()).not.toContain('AI 正在重新產生全班摘要')
    expect(wrapper.find('textarea').element.value).toBe('第二份草稿')
  })

  it('整理結果和原本一樣，也會取代還沒儲存的文字', async () => {
    mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await regroup()
    server = { ...server, preparation_status: 'ready' }
    await poll()
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    expect(wrapper.find('textarea').element.value).toBe('第一份草稿')
  })

  it('沒有送出成功：還沒儲存的文字還在', async () => {
    vi.spyOn(summariesApi, 'generate').mockRejectedValue(new Error('409'))
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await regroup()
    expect(wrapper.find('textarea').element.value).toBe('還沒儲存的文字')
  })

  it('整理失敗：還沒儲存的文字還在，可以繼續改', async () => {
    mockGenerate()
    await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    await regroup()
    server = { ...server, preparation_status: 'failed' }
    await poll()
    expect(wrapper.text()).toContain('重新產生摘要失敗')
    expect(wrapper.text()).not.toContain('新的草稿已經產生好了')
    expect(wrapper.find('textarea').element.value).toBe('還沒儲存的文字')
  })
})

/** v1 已發布，另外有一份 v2 草稿 */
function publishedWithDraft() {
  stored = { 1: summaryOf(1, '學生看到的內容', { summary_status: 'published' }) }
  server = {
    ...server,
    published_version: 1,
    published_versions: [1],
    summary: summaryOf(2, '草稿內容'),
  }
}
const discussionVisible = () => wrapper.getComponent(SummaryDiscussionPanel).isVisible()

describe('發布後先唯讀', () => {
  it('先看到學生看到的版本；按「編輯」才打開草稿和 AI 討論', async () => {
    publishedWithDraft()
    await open()
    expect(wrapper.text()).toContain('學生看到的內容')
    for (const label of ['儲存草稿', '發布摘要', '取消']) expect(button(label)).toBeUndefined()
    expect(wrapper.text()).not.toContain('草稿內容')
    expect(wrapper.find('textarea[maxlength="8000"]').exists()).toBe(false)
    expect(discussionVisible()).toBe(false)

    await click('編輯')
    expect(wrapper.find('textarea').element.value).toBe('草稿內容')
    expect(discussionVisible()).toBe(true)
  })

  function mockDiscard() {
    return vi.spyOn(summariesApi, 'discardDraft').mockImplementation(async () => {
      server = { ...server, summary: stored[1]! }
      return server
    })
  }

  it('取消：確認後刪掉整份草稿，回到已發布的版本；再修改是從已發布的內容開始', async () => {
    publishedWithDraft()
    const discard = mockDiscard()
    await open()
    await click('編輯')
    await wrapper.find('textarea').setValue('改到一半')
    await click('取消')
    expect(wrapper.get('[data-dialog]').text()).toContain('整份草稿會刪除')
    expect(discard).not.toHaveBeenCalled()
    await confirm()
    expect(discard).toHaveBeenCalledWith('t1')
    expect(wrapper.find('[data-dialog]').exists()).toBe(false)
    expect(discussionVisible()).toBe(false)
    expect(document.activeElement?.id).toBe('summary-edit')
    await click('編輯')
    expect(wrapper.find('textarea').element.value).toBe('學生看到的內容')
    expect(wrapper.text()).not.toContain('有還沒儲存的修改')
  })

  it('取消：沒有草稿就不呼叫 API；什麼都沒改直接離開，改過先確認', async () => {
    publishedWithDraft()
    server.summary = stored[1]!
    const discard = mockDiscard()
    await open()
    await click('編輯')
    await click('取消')
    expect(wrapper.find('[data-dialog]').exists()).toBe(false)
    expect(wrapper.find('textarea[maxlength="8000"]').exists()).toBe(false)

    await click('編輯')
    await wrapper.find('textarea').setValue('改到一半')
    await click('取消')
    await confirm()
    expect(wrapper.find('textarea[maxlength="8000"]').exists()).toBe(false)
    expect(discard).not.toHaveBeenCalled()
  })

  it('取消：捨棄失敗留在修改畫面；草稿在別的分頁改過就不刪', async () => {
    publishedWithDraft()
    const discard = mockDiscard().mockRejectedValueOnce(new Error('500'))
    await open()
    await click('編輯')
    await click('取消')
    await confirm()
    expect(wrapper.get('[data-dialog]').text()).toContain('捨棄失敗')
    expect(wrapper.find('textarea').element.value).toBe('草稿內容')

    server = { ...server, summary: summaryOf(2, '別的分頁改的') }
    await confirm()
    expect(discard).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-dialog]').exists()).toBe(false)
    expect(wrapper.text()).toContain('載入最新內容')
  })

  it('沒有草稿：編輯從已發布的內容開始；重新分類後才有草稿', async () => {
    mockGenerate()
    publishedWithDraft()
    server.summary = stored[1]!
    await open()
    expect(button('撤回發布')).toBeDefined()
    await click('編輯')
    expect(wrapper.find('textarea').element.value).toBe('學生看到的內容')
    expect(wrapper.text()).toContain('學生目前看到 Ver. 01')
    expect(button('發布摘要')!.element.disabled).toBe(true)

    await regroup()
    expect(wrapper.text()).toContain('學生看到的內容')
    server = { ...server, summary: summaryOf(2, 'AI 的新草稿'), preparation_status: 'ready' }
    await poll()
    expect(wrapper.find('textarea').element.value).toBe('AI 的新草稿')
  })

  it('編輯到一半切回發布的版本：兩個按鈕都在，再按編輯文字還在', async () => {
    publishedWithDraft()
    server.summary = stored[1]!
    await open()
    await click('編輯')
    await wrapper.find('textarea').setValue('改到一半')
    const select = wrapper.findAllComponents(AppSelect).find((s) => s.isVisible())!
    expect((select.vm.$props as { options: unknown }).options).toEqual([
      { value: 0, label: '草稿' },
      { value: 1, label: 'Ver. 01（學生看到的版本）' },
    ])
    select.vm.$emit('update:modelValue', 1)
    await flushPromises()
    expect(button('儲存草稿')!.isVisible()).toBe(false)
    expect(discussionVisible()).toBe(false)
    expect(button('撤回發布')!.isVisible()).toBe(true)
    await click('編輯')
    expect(wrapper.find('textarea').element.value).toBe('改到一半')
    expect(button('儲存草稿')!.isVisible()).toBe(true)
  })

  it('撤回要先確認，撤回後可以修改', async () => {
    publishedWithDraft()
    const withdraw = vi.spyOn(summariesApi, 'withdraw').mockImplementation(async () => {
      server = { ...server, published_version: null }
      return { summary_status: 'withdrawn' }
    })
    await open()
    await click('撤回發布')
    expect(withdraw).not.toHaveBeenCalled()
    await confirm()
    expect(withdraw).toHaveBeenCalledWith('t1')
    expect(wrapper.find('textarea').element.value).toBe('草稿內容')
  })
})

describe('儲存與發布', () => {
  function mockWrites() {
    const calls: string[] = []
    vi.spyOn(summariesApi, 'review').mockImplementation(async (_id, text) => {
      calls.push(`review:${text.overview}`)
      server = { ...server, summary: { ...server.summary!, ...text, summary_status: 'reviewed' } }
      return { version: server.summary!.version, summary_status: 'reviewed' }
    })
    vi.spyOn(summariesApi, 'publish').mockImplementation(async () => {
      calls.push('publish')
      const { version } = server.summary!
      server = {
        ...server,
        published_version: version,
        published_versions: [version, ...server.published_versions],
        summary: { ...server.summary!, summary_status: 'published' },
      }
      return { version, summary_status: 'published' }
    })
    return calls
  }

  it('發布：確認後送出畫面上的文字、審閱再發布，回到唯讀', async () => {
    publishedWithDraft()
    const calls = mockWrites()
    await open()
    await click('編輯')
    await wrapper.find('textarea').setValue('改好的內容')
    await click('發布摘要')
    expect(calls).toEqual([])
    expect(wrapper.get('[data-dialog]').text()).toContain('從 Ver. 01 改看到 Ver. 02')
    await confirm()
    expect(calls).toEqual(['review:改好的內容', 'publish'])
    expect(wrapper.find('textarea[maxlength="8000"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('改好的內容')
    expect(wrapper.text()).toContain('Ver. 02')
  })

  it('發布後不再顯示「新的草稿已經產生好了」', async () => {
    mockWrites()
    mockGenerate()
    await open()
    await regroup()
    server = { ...server, summary: summaryOf(1, 'AI 的新草稿'), preparation_status: 'ready' }
    await poll()
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    await click('發布摘要')
    await confirm()
    expect(button('撤回發布')).toBeDefined()
    expect(document.activeElement?.id).toBe('summary-edit')
    expect(wrapper.text()).not.toContain('新的草稿已經產生好了')
  })

  it('發布失敗：留在修改畫面，可以直接重試', async () => {
    const calls = mockWrites()
    await open()
    await wrapper.find('textarea').setValue('改好的內容')
    vi.mocked(summariesApi.publish).mockRejectedValueOnce(new Error('boom'))
    await click('發布摘要')
    await confirm()
    expect(wrapper.get('[data-dialog]').text()).toContain('發布失敗')
    await confirm()
    expect(calls).toEqual(['review:改好的內容', 'review:改好的內容', 'publish'])
    expect(wrapper.find('[data-dialog]').exists()).toBe(false)
  })

  it('別的分頁改過：不儲存也不發布，文字留著，載入最新內容後才能繼續', async () => {
    const calls = mockWrites()
    const edit = vi.spyOn(summariesApi, 'edit')
    await open()
    await wrapper.find('textarea').setValue('我的修改')
    server = { ...server, summary: summaryOf(1, '別的分頁的內容') }
    await click('發布摘要')
    await confirm()
    expect(calls).toEqual([])
    expect(wrapper.text()).toContain('已經在其他地方更新')
    expect(wrapper.find('textarea').element.value).toBe('我的修改')
    expect(button('儲存草稿')!.element.disabled).toBe(true)
    expect(edit).not.toHaveBeenCalled()

    await click('載入最新內容')
    expect(wrapper.find('textarea').element.value).toBe('別的分頁的內容')
    expect(button('發布摘要')!.element.disabled).toBe(false)
  })

  it('儲存期間又打的字會留著', async () => {
    let finish = () => {}
    vi.spyOn(summariesApi, 'edit').mockImplementation(async (_id, text) => {
      await new Promise<void>((resolve) => (finish = resolve))
      server = { ...server, summary: { ...server.summary!, ...text } }
      return { summary: server.summary! }
    })
    await open()
    await wrapper.find('textarea').setValue('第一段')
    await click('儲存草稿')
    await wrapper.find('textarea').setValue('第一段，再補充')
    finish()
    await flushPromises()
    expect(wrapper.find('textarea').element.value).toBe('第一段，再補充')
    expect(wrapper.text()).not.toContain('已經在其他地方更新')
    expect(button('儲存草稿')!.element.disabled).toBe(false)
  })

  const sections = {
    viewpoint_summary: '第一份草稿',
    discussion_questions: ['原本的追問'],
    limitations: ['原本的限制'],
    groups: [
      {
        name: '支持',
        conditions: '',
        count: 1,
        percentage: 50,
        report_ids: ['r1'],
        reasons: ['原本的理由'],
        internal_differences: ['組內的差異'],
      },
    ],
  }

  it('改理由、追問、限制都算修改；儲存後不會被當成別人改過', async () => {
    server.summary = summaryOf(1, '第一份草稿', sections)
    const edit = vi.spyOn(summariesApi, 'edit').mockImplementation(async (_id, text) => {
      const old = server.summary!
      server = {
        ...server,
        summary: {
          ...old,
          overview: text.overview,
          // 跟後端一樣：觀點總結原本和全班摘要相同時，跟著一起改
          viewpoint_summary: text.overview,
          discussion_questions: text.discussion_questions ?? old.discussion_questions,
          limitations: text.limitations ?? old.limitations,
          groups: old.groups.map((g, i) => ({
            ...g,
            reasons: text.group_reasons?.[i] ?? g.reasons,
          })),
        },
      }
      return { summary: server.summary! }
    })
    await open()
    const areas = () => wrapper.findAll<HTMLTextAreaElement>('textarea[maxlength="8000"]').slice(2)
    const values = () => areas().map((area) => area.element.value)
    expect(values()).toEqual(['原本的理由', '原本的追問', '原本的限制'])
    expect(wrapper.text()).toContain('組內的差異')
    expect(button('儲存草稿')!.element.disabled).toBe(true)

    await wrapper.find('textarea').setValue('新的摘要')
    await areas()[1]!.setValue('新的追問\n第二題')
    await click('儲存草稿')
    expect(edit).toHaveBeenCalledWith('t1', {
      overview: '新的摘要',
      viewpoint_summary: '第一份草稿',
      discussion_questions: ['新的追問', '第二題'],
    })
    expect(wrapper.text()).not.toContain('已經在其他地方更新')
    expect(wrapper.text()).toContain('草稿已儲存')
    expect(button('儲存草稿')!.element.disabled).toBe(true)
    expect(values()).toEqual(['原本的理由', '新的追問\n第二題', '原本的限制'])
  })

  it('別的分頁只改了追問也算改過', async () => {
    server.summary = summaryOf(1, '第一份草稿', sections)
    const edit = vi.spyOn(summariesApi, 'edit')
    await open()
    await wrapper.find('textarea').setValue('我的修改')
    server.summary = { ...server.summary!, discussion_questions: ['別人改的追問'] }
    await click('儲存草稿')
    expect(edit).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('已經在其他地方更新')
  })

  it('唯讀畫面顯示理由、組內差異、追問和限制；和全班摘要相同的觀點總結不重複', async () => {
    publishedWithDraft()
    stored[1] = summaryOf(1, '第一份草稿', { ...sections, summary_status: 'published' })
    await open()
    for (const text of ['原本的理由', '組內的差異', '原本的追問', '原本的限制'])
      expect(wrapper.text()).toContain(text)
    expect(wrapper.text().split('第一份草稿')).toHaveLength(2)
    expect(wrapper.text()).not.toContain('觀點總結')
  })

  it('換到另一個已發布的活動後，離開時不再提醒上一個活動的修改', async () => {
    const warnsOnLeave = () =>
      !window.dispatchEvent(new Event('beforeunload', { cancelable: true }))
    const router = await open()
    await wrapper.find('textarea').setValue('還沒儲存的文字')
    expect(warnsOnLeave()).toBe(true)
    publishedWithDraft()
    await router.push('/c1/t2')
    await flushPromises()
    expect(wrapper.text()).toContain('學生看到的內容')
    expect(warnsOnLeave()).toBe(false)
  })

  it('切到學生報告再回來，還沒儲存的文字還在', async () => {
    const router = await open()
    await wrapper.find('textarea').setValue('還沒儲存')
    await router.replace('/c1/t1?tab=reports')
    await flushPromises()
    await router.replace('/c1/t1')
    await flushPromises()
    expect(wrapper.find('textarea').element.value).toBe('還沒儲存')
  })
})

describe('查看以前的版本', () => {
  const group = (name: string, id: string) => ({
    name,
    conditions: '',
    count: 1,
    percentage: 50,
    report_ids: [id],
  })
  /** v1 被 v3 取代（v2 沒發布過），另外有 v4 草稿 */
  function history() {
    stored = {
      1: summaryOf(1, '第一版內容', {
        summary_status: 'withdrawn',
        groups: [group('舊的分組', 'r1')],
      }),
      3: summaryOf(3, '第三版內容', {
        summary_status: 'published',
        groups: [group('新的分組', 'r3')],
      }),
    }
    server = {
      ...server,
      published_version: 3,
      published_versions: [3, 1],
      summary: summaryOf(4, '草稿內容'),
    }
  }
  const select = () => wrapper.findAllComponents(AppSelect).find((s) => s.isVisible())!
  async function choose(version: number) {
    select().vm.$emit('update:modelValue', version)
    await flushPromises()
  }

  it('選單列出發布過的版本和草稿；舊版唯讀，可以回到目前版本', async () => {
    history()
    await open()
    expect((select().vm.$props as { options: unknown }).options).toEqual([
      { value: 0, label: '草稿' },
      { value: 3, label: 'Ver. 03（學生看到的版本）' },
      { value: 1, label: 'Ver. 01' },
    ])
    await choose(1)
    expect(wrapper.text()).toContain('第一版內容')
    expect(wrapper.text()).toContain('舊版')
    expect(wrapper.text()).not.toContain('第三版內容')
    for (const label of ['編輯', '撤回發布', '取消', '儲存草稿', '發布摘要'])
      expect(button(label)).toBeUndefined()
    expect(discussionVisible()).toBe(false)

    await choose(3)
    expect(wrapper.text()).toContain('第三版內容')
    await choose(0)
    expect(wrapper.find('textarea').element.value).toBe('草稿內容')
  })

  it('修改到一半去看舊版，回來時文字還在', async () => {
    history()
    await open()
    await click('編輯')
    await wrapper.find('textarea').setValue('改到一半')
    await choose(1)
    expect(button('儲存草稿')!.isVisible()).toBe(false)
    await choose(0)
    expect(button('儲存草稿')!.isVisible()).toBe(true)
    expect(wrapper.find('textarea').element.value).toBe('改到一半')
  })

  it('學生報告用選到那一版的分組；重新進來固定是發布的版本', async () => {
    history()
    const router = await open()
    await choose(1)
    await router.replace('/c1/t1?tab=reports&group=g1')
    await flushPromises()
    const groups = () => wrapper.getComponent(StudentReportsTab).props('groups')
    expect(groups()).toMatchObject([{ name: '舊的分組', report_ids: ['r1'] }])

    // 換版本時清掉群組篩選，不會套到別的分組
    await router.replace('/c1/t1?group=g1')
    await flushPromises()
    await choose(3)
    expect(router.currentRoute.value.query.group).toBeUndefined()

    wrapper.unmount()
    await open('/c1/t1?version=1')
    expect(wrapper.text()).toContain('第三版內容')
    expect(wrapper.text()).not.toContain('第一版內容')
  })
})

describe('AI 討論可以收起', () => {
  const toggle = () => wrapper.find('#summary-discussion-toggle')

  it('收起再打開：對話和打到一半的字都還在；焦點回到開關', async () => {
    vi.spyOn(summariesApi, 'discuss').mockResolvedValue({
      reply: '可以把兩組合併',
      regroup_instruction: null,
      version: 1,
    })
    await open()
    expect(discussionVisible()).toBe(true)
    expect(toggle().attributes('aria-expanded')).toBe('true')
    const input = () => wrapper.getComponent(SummaryDiscussionPanel).get('textarea')
    await input().setValue('為什麼分開？')
    await input().trigger('keydown', { key: 'Enter' })
    await flushPromises()
    await input().setValue('打到一半')

    await wrapper.get('[aria-label="收起 AI 討論"]').trigger('click')
    expect(discussionVisible()).toBe(false)
    expect(toggle().attributes('aria-expanded')).toBe('false')
    expect(document.activeElement?.id).toBe('summary-discussion-toggle')

    await toggle().trigger('click')
    expect(discussionVisible()).toBe(true)
    expect(wrapper.getComponent(SummaryDiscussionPanel).text()).toContain('可以把兩組合併')
    expect(input().element.value).toBe('打到一半')
  })

  it('收起時重新分類照樣完成並通知', async () => {
    mockGenerate()
    await open()
    await regroup()
    await toggle().trigger('click')
    server = { ...server, summary: summaryOf(1, '第二份草稿'), preparation_status: 'ready' }
    await poll()
    expect(discussionVisible()).toBe(false)
    expect(wrapper.text()).toContain('新的草稿已經產生好了')
    expect(wrapper.find('textarea').element.value).toBe('第二份草稿')
  })

  it('小螢幕預設收起；看發布的版本時沒有開關', async () => {
    setScreen(false)
    publishedWithDraft()
    await open()
    expect(toggle().exists()).toBe(false)
    await click('編輯')
    expect(toggle().isVisible()).toBe(true)
    expect(discussionVisible()).toBe(false)
    await toggle().trigger('click')
    expect(discussionVisible()).toBe(true)
  })
})

describe('filter the summary by group', () => {
  const group = (name: string) => ({
    name,
    conditions: `${name}的條件`,
    count: 1,
    percentage: 50,
    report_ids: [],
  })
  const visibleGroups = () =>
    wrapper
      .findAllComponents(GroupCard)
      .filter((card) => card.isVisible())
      .map((card) => card.props('name'))
  const tag = (name: string) => wrapper.get(`button[aria-pressed]:has([title="${name}"])`)

  it('donut and tags share one selection; unsaved text survives; regrouping resets it', async () => {
    const groups = [group('甲組'), group('乙組')]
    server = { ...server, summary: summaryOf(1, '第一份草稿', { groups }) }
    await open()
    expect(visibleGroups()).toEqual(['甲組', '乙組'])
    const overview = () => wrapper.get('textarea')
    await overview().setValue('打到一半')

    wrapper.getComponent(DonutChart).vm.$emit('update:selected', 1)
    await flushPromises()
    expect(visibleGroups()).toEqual(['乙組'])
    expect(tag('乙組').attributes('aria-pressed')).toBe('true')
    expect(overview().isVisible()).toBe(false)

    await tag('甲組').trigger('click')
    expect(visibleGroups()).toEqual(['甲組'])
    await tag('甲組').trigger('click')
    expect(visibleGroups()).toEqual(['甲組', '乙組'])
    expect(overview().element.value).toBe('打到一半')

    await tag('乙組').trigger('click')
    mockGenerate()
    await regroup()
    server = {
      ...server,
      summary: summaryOf(1, '新草稿', { groups: [group('丙組'), group('丁組')] }),
      preparation_status: 'ready',
    }
    await poll()
    expect(visibleGroups()).toEqual(['丙組', '丁組'])
  })
})
