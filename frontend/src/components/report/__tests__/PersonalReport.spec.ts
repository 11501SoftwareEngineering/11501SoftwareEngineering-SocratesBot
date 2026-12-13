import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import type { PersonalReport as Report } from '@/api/sessions'
import PersonalReport from '../PersonalReport.vue'

const { printElement } = vi.hoisted(() => ({
  printElement: vi.fn<(element: HTMLElement, title: string) => Promise<void>>(),
}))
vi.mock('@/lib/printElement', () => ({ printElement }))

function report(overrides: Partial<Report> = {}): Report {
  return {
    report_id: 'report-1',
    session_id: 'session-1',
    topic_id: 'topic-1',
    version: 1,
    completed_turns: 10,
    completion_reason: 'turn_limit',
    viewpoint_status: null,
    reasons: [],
    strongest_reason: null,
    focus_connection: null,
    other_perspectives: null,
    open_questions: [],
    final_viewpoint: '學生認為提示設計及分類也需要自行思考。',
    viewpoint_summary: '學生區分分析與資料整理，並提出辯護。',
    evidence_status: 'partial',
    limitations: '可以再釐清分類與核心推理的具體差異。',
    challenges: [{ challenge: 'AI 分類是否影響個人貢獻？', responded: true }],
    revision_or_defense: '學生維持立場，認為分類與提示設計需要思考。',
    timeline: [
      {
        turn: 7,
        question: '資料整理與分析如何區分？',
        evidence: '分析由自己完成。',
        viewpoint_before: null,
        viewpoint_after: null,
        change_type: null,
        attribution: 'none',
      },
    ],
    ...overrides,
  }
}
let wrapper: VueWrapper | undefined
function render(value: Report) {
  wrapper = mount(PersonalReport, { props: { report: value, name: 'Dev Student' } })
  return wrapper
}
afterEach(() => {
  wrapper?.unmount()
  wrapper = undefined
  vi.clearAllMocks()
})

describe('論點呈現與具體限制', () => {
  it.each(['sufficient', 'partial', 'insufficient'] as const)(
    '只要有論點，內部證據等級 %s 也顯示已整理論點並保留限制',
    (evidence_status) => {
      const view = render(report({ evidence_status }))
      expect(view.text()).toContain('已整理論點')
      expect(view.text()).toContain('具體限制與待釐清事項')
      expect(view.text()).toContain('可以再釐清分類與核心推理的具體差異。')
      expect(view.text()).toContain('學生維持立場')
      expect(view.text()).not.toContain('部分證據')
      expect(view.text()).not.toContain('未完成或證據不足')
      expect(view.text()).not.toContain('證據部分不足')
      expect(view.find('[aria-labelledby="report-gaps"]').classes()).not.toContain(
        'border-destructive',
      )
    },
  )
  it('有論點且沒有具體限制時，不憑部分等級製造警示', () => {
    const view = render(report({ limitations: null }))
    expect(view.text()).toContain('已整理論點')
    expect(view.find('[aria-labelledby="report-gaps"]').exists()).toBe(false)
  })
  it('真的沒有可辨認論點時才顯示證據不足', () => {
    const view = render(
      report({
        final_viewpoint: '  ',
        evidence_status: 'insufficient',
        viewpoint_summary: '只有無關回答。',
        limitations: '尚無可辨認主張。',
      }),
    )
    expect(view.text()).toContain('證據不足')
    expect(view.text()).not.toContain('已整理論點')
    expect(view.find('[aria-labelledby="report-gaps"]').classes()).toContain('border-destructive')
  })
  it('沒有學生回答時不虛構論點', () => {
    const view = render(
      report({ completed_turns: 0, final_viewpoint: '', viewpoint_summary: '尚未提交回答。' }),
    )
    expect(view.text()).toContain('尚未提交回答。')
    expect(view.text()).toContain('證據不足')
    expect(view.text()).not.toContain('已整理論點')
  })
  it('匯出 PDF 使用相同的已整理論點、具體限制與學生回覆', async () => {
    let printed = ''
    printElement.mockImplementation(async (element) => {
      printed = element.outerHTML
    })
    const view = render(report())
    await view.get('button').trigger('click')
    await flushPromises()
    expect(printElement).toHaveBeenCalledOnce()
    expect(printed).toContain('已整理論點')
    expect(printed).toContain('具體限制與待釐清事項')
    expect(printed).toContain('分析由自己完成。')
    expect(printed).not.toContain('未完成或證據不足')
    expect(printed).not.toContain('部分證據')
  })
})
