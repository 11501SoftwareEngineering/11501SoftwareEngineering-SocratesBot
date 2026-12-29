import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises, enableAutoUnmount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import CourseFormDialog from '@/components/teacher/CourseFormDialog.vue'
import SummaryReviewTab from '../perspective/SummaryReviewTab.vue'
import { coursesApi } from '@/api/courses'
import { summariesApi, type TeacherSummaryResponse } from '@/api/summaries'

const data: TeacherSummaryResponse = {
  topic_status: 'summary',
  published_version: null,
  published_versions: [],
  summary: {
    summary_id: 's',
    version: 1,
    summary_status: 'draft',
    overview: 'Overview',
    viewpoint_summary: 'View',
    groups: [],
    denominator: 0,
    ungrouped_report_ids: [],
  },
}
enableAutoUnmount(afterEach)
afterEach(() => {
  vi.restoreAllMocks()
})

function mountReview(summary = data.summary) {
  const wrapper = mount(SummaryReviewTab, {
    props: {
      topicId: 't',
      data: { ...data, summary },
      afterPublish: async () => {},
      afterDiscard: async () => {},
    },
    global: { plugins: [VueQueryPlugin], stubs: { DonutChart: true } },
  })
  const button = (label: string) => {
    const found = wrapper.findAll('button').find((b) => b.text().includes(label))
    if (!found) throw new Error(label)
    return found
  }
  return { wrapper, button }
}

describe('teacher input limits', () => {
  it.each([
    ['name', 'input', 255],
    ['description', 'textarea', 2000],
  ] as const)(
    'preserves oversized course %s and blocks submission until corrected',
    async (key, selector, limit) => {
      const course = { name: 'A', description: 'B', [key]: '文'.repeat(limit + 1) }
      const update = vi.spyOn(coursesApi, 'update').mockResolvedValue(undefined as never)
      const wrapper = mount(CourseFormDialog, {
        props: { open: false, course: { course_id: 'c', ...course } },
        global: {
          plugins: [VueQueryPlugin],
          stubs: {
            FormDialog: {
              template: '<form @submit.prevent="$emit(\'submit\')"><slot /></form>',
              emits: ['submit'],
            },
          },
        },
      })
      await wrapper.setProps({ open: true })
      const input = wrapper.get(selector)
      expect(input.element.maxLength).toBe(limit)
      expect(input.element.value).toBe(course[key])
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(update).not.toHaveBeenCalled()
      await input.setValue('文'.repeat(limit))
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(update).toHaveBeenCalledWith('c', { ...course, [key]: '文'.repeat(limit) })
    },
  )

  it.each(['overview', 'viewpoint_summary'] as const)(
    'guards saving and publishing for %s',
    async (key) => {
      const edit = vi.spyOn(summariesApi, 'edit').mockResolvedValue(undefined as never)
      const oversized = { ...data.summary!, [key]: '文'.repeat(8001) }
      vi.spyOn(summariesApi, 'get').mockResolvedValue({ ...data, summary: oversized })
      const { wrapper, button } = mountReview(oversized)
      const fields = wrapper.findAll('textarea')
      expect(fields.map((f) => f.element.maxLength)).toEqual([8000, 8000, 8000, 8000])
      const field = fields[key === 'overview' ? 0 : 1]!
      expect(field.element.value).toBe(oversized[key])
      expect(button('發布摘要').element.disabled).toBe(true)

      for (const value of ['字'.repeat(8002), '   ']) {
        await field.setValue(value)
        expect(button('儲存草稿').element.disabled).toBe(true)
        expect(button('發布摘要').element.disabled).toBe(true)
        await button('儲存草稿').trigger('click')
        await flushPromises()
        expect(edit).not.toHaveBeenCalled()
      }

      const valid = '字'.repeat(8000)
      await field.setValue(valid)
      expect(button('發布摘要').element.disabled).toBe(false)
      await button('儲存草稿').trigger('click')
      await flushPromises()
      expect(edit).toHaveBeenCalledWith('t', {
        overview: 'Overview',
        viewpoint_summary: 'View',
        [key]: valid,
      })
    },
  )

  it('sends only the edited sections and lets the teacher remove items', async () => {
    const edit = vi.spyOn(summariesApi, 'edit').mockResolvedValue(undefined as never)
    const summary = {
      ...data.summary!,
      groups: [
        {
          name: 'G',
          conditions: 'C',
          count: 1,
          percentage: 100,
          report_ids: ['r'],
          reasons: ['Keep', 'Remove'],
        },
      ],
      discussion_questions: ['Unsuitable question'],
      limitations: ['Limit'],
    }
    vi.spyOn(summariesApi, 'get').mockResolvedValue({ ...data, summary })
    const { wrapper, button } = mountReview(summary)
    const [, , reasons, questions, limitations] = wrapper.findAll('textarea')
    await reasons!.setValue('Keep\n')
    await questions!.setValue('')
    await limitations!.setValue('字'.repeat(8001))
    expect(button('儲存草稿').element.disabled).toBe(true)
    await limitations!.setValue('Limit')
    await button('儲存草稿').trigger('click')
    await flushPromises()
    expect(edit).toHaveBeenCalledWith('t', {
      overview: 'Overview',
      viewpoint_summary: 'View',
      discussion_questions: [],
      limitations: undefined,
      group_reasons: [['Keep']],
    })
  })
})
