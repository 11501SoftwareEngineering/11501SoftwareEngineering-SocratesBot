import AppCheckbox from '@/components/common/AppCheckbox.vue'
import LongTextField from '@/components/form/LongTextField.vue'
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

function mountReview(canEdit = true) {
  const wrapper = mount(SummaryReviewTab, {
    props: { topicId: 't', data, canEdit, isTeacher: canEdit },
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
    'guards save, review and publication for %s',
    async (key) => {
      const edit = vi.spyOn(summariesApi, 'edit').mockResolvedValue(undefined as never)
      const review = vi.spyOn(summariesApi, 'review').mockResolvedValue(undefined as never)
      const publish = vi.spyOn(summariesApi, 'publish').mockResolvedValue(undefined as never)
      const { wrapper, button } = mountReview()
      const summary = {
        ...data.summary!,
        summary_status: 'reviewed' as const,
        [key]: '文'.repeat(8001),
      }
      await wrapper.setProps({ data: { ...data, summary } })
      const fields = wrapper.findAllComponents(LongTextField)
      expect(fields.map((f) => f.props('maxlength'))).toEqual([8000, 8000, 8000, 8000])
      const field = fields[key === 'overview' ? 0 : 1]!
      const setField = async (value: string) => {
        field.vm.$emit('update:modelValue', value)
        await flushPromises()
      }
      const checkbox = wrapper.getComponent(AppCheckbox)
      expect(field.props('modelValue')).toBe(summary[key])
      expect(checkbox.props('modelValue')).toBe(true)
      expect(checkbox.props('disabled')).toBe(true)
      expect(button('發布摘要').element.disabled).toBe(true)
      await button('發布摘要').trigger('click')
      // Simulate a component update even though the checkbox is disabled.
      checkbox.vm.$emit('update:modelValue', false)
      await flushPromises()
      expect(publish).not.toHaveBeenCalled()
      expect(edit).not.toHaveBeenCalled()

      for (const value of ['字'.repeat(8001), '   ']) {
        await setField(value)
        expect(button('儲存修改').element.disabled).toBe(true)
        expect(checkbox.props('disabled')).toBe(true)
        await button('儲存修改').trigger('click')
        checkbox.vm.$emit('update:modelValue', true)
        await flushPromises()
        expect(edit).not.toHaveBeenCalled()
        expect(review).not.toHaveBeenCalled()
      }
      await button('還原').trigger('click')
      expect(field.props('modelValue')).toBe(summary[key])
      const valid = '字'.repeat(8000)
      const payload = { overview: 'Overview', viewpoint_summary: 'View', [key]: valid }
      await setField(valid)
      expect(button('發布摘要').element.disabled).toBe(true)
      await button('儲存修改').trigger('click')
      await flushPromises()
      expect(edit).toHaveBeenCalledWith('t', payload)
      expect(checkbox.props('disabled')).toBe(false)
      await checkbox.get('input').setValue(true)
      await flushPromises()
      expect(review).toHaveBeenCalledWith('t', payload)
      await wrapper.setProps({ data: { ...data, summary: { ...summary, ...payload } } })
      expect(button('發布摘要').element.disabled).toBe(false)
      await button('發布摘要').trigger('click')
      await flushPromises()
      expect(publish).toHaveBeenCalledWith('t')
    },
  )

  it('sends only the edited sections and lets the teacher remove items', async () => {
    const edit = vi.spyOn(summariesApi, 'edit').mockResolvedValue(undefined as never)
    const { wrapper, button } = mountReview()
    const group = { name: 'G', conditions: 'C', count: 1, percentage: 100, report_ids: ['r'] }
    const summary = {
      ...data.summary!,
      groups: [{ ...group, reasons: ['Keep', 'Remove'] }],
      discussion_questions: ['Unsuitable question'],
      limitations: ['Limit'],
    }
    await wrapper.setProps({ data: { ...data, summary: { ...summary, summary_id: 's2' } } })
    const [, , reasons, questions] = wrapper.findAllComponents(LongTextField)
    reasons!.vm.$emit('update:modelValue', 'Keep\n')
    questions!.vm.$emit('update:modelValue', '')
    await flushPromises()
    await button('儲存修改').trigger('click')
    await flushPromises()
    expect(edit).toHaveBeenCalledWith('t', {
      overview: 'Overview',
      viewpoint_summary: 'View',
      discussion_questions: [],
      limitations: undefined,
      group_reasons: [['Keep']],
    })
  })

  it('renders the summary read-only without edit permission', async () => {
    const { wrapper } = mountReview(false)
    await vi.waitFor(() => expect(wrapper.text()).toContain('Overview'))
    expect(wrapper.text()).toContain('View')
    expect(wrapper.find('textarea,button,input').exists()).toBe(false)
  })
})
