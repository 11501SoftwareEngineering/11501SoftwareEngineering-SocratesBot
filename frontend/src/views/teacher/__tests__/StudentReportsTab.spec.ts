import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { AxiosError, AxiosHeaders } from 'axios'
import { useAuthStore } from '@/stores/auth'
import { summariesApi, summaryKeys, type TeachingReport, type TopicReports } from '@/api/summaries'
import StudentReportsTab from '../perspective/StudentReportsTab.vue'

vi.mock('@/api/summaries', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/summaries')>()
  return {
    ...actual,
    summariesApi: { ...actual.summariesApi, reports: vi.fn<typeof actual.summariesApi.reports>() },
  }
})

const original: TeachingReport = {
  report_id: 'r1',
  version: 1,
  session_id: 's1',
  topic_id: 't1',
  completed_turns: 1,
  completion_reason: 'completed',
  student_display_name: 'Student One',
  viewpoint_summary: '原始中文報告',
  final_viewpoint: '原始觀點',
  viewpoint_status: '',
  reasons: [],
  strongest_reason: null,
  challenges: [],
  revision_or_defense: null,
  focus_connection: null,
  other_perspectives: null,
  open_questions: [],
  evidence_status: 'partial',
  limitations: null,
  timeline: [
    {
      turn: 1,
      question: '原始中文開場',
      evidence: '學生原話',
      viewpoint_before: null,
      viewpoint_after: null,
      change_type: null,
      attribution: 'none',
    },
  ],
}
const rows: TopicReports = {
  class_size: 1,
  completed_count: 1,
  ready_count: 1,
  processing_count: 0,
  failed_count: 0,
  reports: [original],
}
function translated(summary: string, opening: string): TopicReports {
  return {
    ...rows,
    reports: [
      {
        ...original,
        viewpoint_summary: summary,
        timeline: [{ ...original.timeline![0]!, question: opening }],
      },
    ],
  }
}

describe('teacher selected report language', () => {
  let wrapper: VueWrapper
  let client: QueryClient
  let pinia: ReturnType<typeof createPinia>

  beforeEach(() => {
    vi.resetAllMocks()
    client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    pinia = createPinia()
    vi.mocked(summariesApi.reports).mockResolvedValue(
      translated('English report', 'English opening'),
    )
    wrapper = mount(StudentReportsTab, {
      attachTo: document.body,
      props: { data: rows, groups: [] },
      global: {
        plugins: [pinia, [VueQueryPlugin, { queryClient: client }]],
        stubs: {
          PersonalReport: {
            props: ['report', 'name'],
            template:
              '<section>{{ report.viewpoint_summary }} {{ report.timeline[0].question }}</section>',
          },
        },
      },
    })
  })
  afterEach(() => {
    wrapper.unmount()
    client.clear()
    document.body.innerHTML = ''
  })

  async function openReport() {
    await wrapper
      .findAll('button')
      .find((button) => button.text().includes('檢視'))!
      .trigger('click')
    await flushPromises()
    return document.body.querySelector('[role="dialog"]')!
  }

  it('only fetches the selected authorized report and renders its translated opening', async () => {
    expect(summariesApi.reports).not.toHaveBeenCalled()
    const dialog = await openReport()
    expect(summariesApi.reports).toHaveBeenCalledWith('t1', 's1', { original: false })
    expect(dialog.textContent).toContain('English report')
    expect(dialog.textContent).toContain('English opening')
    expect(original.viewpoint_summary).toBe('原始中文報告')
    expect(original.timeline![0]!.question).toBe('原始中文開場')
  })

  it('refreshes an already-open dialog when the report query is invalidated after a language change', async () => {
    const dialog = await openReport()
    vi.mocked(summariesApi.reports).mockResolvedValue(translated('Informe', 'Apertura'))
    await client.invalidateQueries({ queryKey: summaryKeys.reports('t1') })
    await flushPromises()
    expect(dialog.textContent).toContain('Informe')
    expect(dialog.textContent).toContain('Apertura')
    expect(dialog.textContent).not.toContain('English report')
  })

  it('shows the existing error/reload state instead of silently showing the original language', async () => {
    vi.mocked(summariesApi.reports).mockRejectedValue(new Error('Translation unavailable'))
    const dialog = await openReport()
    expect(dialog.querySelector('[role="alert"]')).not.toBeNull()
    expect(dialog.textContent).not.toContain(original.viewpoint_summary)
  })

  it('offers translation retry and original report, with a persistent original notice and no change to preference', async () => {
    const error = new AxiosError('Translation failed', 'ERR_BAD_RESPONSE', undefined, undefined, {
      status: 502,
      statusText: 'Bad Gateway',
      headers: new AxiosHeaders(),
      data: {},
      config: { headers: new AxiosHeaders() },
    })
    vi.mocked(summariesApi.reports)
      .mockRejectedValueOnce(error)
      .mockImplementation(async (_topic, _session, options) =>
        options?.original ? rows : translated('English report', 'English opening'),
      )
    const dialog = await openReport()
    expect(dialog.textContent).toContain('載入原文')
    expect(dialog.textContent).toContain('再試一次翻譯')
    const button = [...dialog.querySelectorAll('button')].find((b) =>
      b.textContent?.includes('載入原文'),
    )!
    button.click()
    await flushPromises()
    expect(summariesApi.reports).toHaveBeenLastCalledWith('t1', 's1', { original: true })
    expect(dialog.textContent).toContain('目前顯示報告與開場訊息的原文')
    expect(dialog.textContent).toContain(original.viewpoint_summary)
    expect(dialog.textContent).toContain(original.timeline![0]!.question)
    const retry = [...dialog.querySelectorAll('button')].find((b) =>
      b.textContent?.includes('再試一次翻譯'),
    )!
    retry.click()
    await flushPromises()
    expect(summariesApi.reports).toHaveBeenLastCalledWith('t1', 's1', { original: false })
    expect(dialog.textContent).toContain('English report')
    expect(dialog.textContent).not.toContain('目前顯示報告與開場訊息的原文')
  })

  it('resets original mode when the viewing teacher changes language', async () => {
    const auth = useAuthStore(pinia)
    auth.user = {
      account_id: 'teacher',
      name: 'Teacher',
      role: 'TEACHER',
      roles: ['TEACHER'],
      preferred_language: 'en',
      must_change_password: false,
    }
    const error = new AxiosError('Timeout', 'ECONNABORTED')
    vi.mocked(summariesApi.reports).mockRejectedValueOnce(error).mockResolvedValue(rows)
    const dialog = await openReport()
    ;[...dialog.querySelectorAll('button')]
      .find((b) => b.textContent?.includes('載入原文'))!
      .click()
    await flushPromises()
    expect(summariesApi.reports).toHaveBeenLastCalledWith('t1', 's1', { original: true })
    vi.mocked(summariesApi.reports).mockResolvedValue(translated('Informe', 'Apertura'))
    auth.user.preferred_language = 'es'
    await flushPromises()
    expect(summariesApi.reports).toHaveBeenLastCalledWith('t1', 's1', { original: false })
    expect(dialog.textContent).toContain('Informe')
  })
})
