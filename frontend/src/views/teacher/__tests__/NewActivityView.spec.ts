import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { aiApi } from '@/api/ai'
import { topicsApi } from '@/api/topics'
import LongTextField from '@/components/form/LongTextField.vue'
import zhTW from '@/i18n/locales/zh-TW'
import NewActivityView from '../NewActivityView.vue'

vi.mock('@/composables/useCourse', () => ({ useCourse: () => ({ data: ref() }) }))
vi.mock('@/composables/useTactile', () => ({ useTactile: () => ({}) }))
vi.mock('@/components/ui/button', () => ({
  Button: { template: '<button><slot /></button>' },
}))
vi.mock('@/composables/useUiLanguage', () => ({
  useUiLanguage: () => ({ language: ref('zh-TW') }),
}))

describe('NewActivityView', () => {
  it('guides teachers and submits a short description', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        {
          path: '/teacher/courses/:courseId/activities/new',
          component: NewActivityView,
        },
        {
          path: '/teacher/courses/:courseId/activities/:topicId/setup',
          name: 'TeacherActivitySetup',
          component: { template: '<div />' },
        },
      ],
    })
    await router.push('/teacher/courses/course-1/activities/new')
    await router.isReady()
    const replace = vi.spyOn(router, 'replace')
    const settings = vi.spyOn(aiApi, 'settings').mockResolvedValue({} as never)
    const create = vi.spyOn(topicsApi, 'create').mockResolvedValue({ topic_id: 'topic-1' } as never)
    const i18n = createI18n({ legacy: false, locale: 'zh-TW', messages: { 'zh-TW': zhTW } })
    const wrapper = mount(NewActivityView, {
      global: {
        plugins: [VueQueryPlugin, i18n, router],
        stubs: { PageTitle: true, AppSelect: true, RouterLink: true },
      },
    })

    try {
      const description = wrapper.findComponent(LongTextField)
      expect(description.props('placeholder')).toContain('請盡量詳細描述活動設定')
      expect(description.props('placeholder')).toContain('電車難題')
      description.vm.$emit('update:modelValue', '  校園午餐的食物浪費  ')
      await flushPromises()
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(create).toHaveBeenCalledWith(
        'course-1',
        expect.objectContaining({ course_description: '校園午餐的食物浪費' }),
      )
      expect(replace).toHaveBeenCalledWith({
        name: 'TeacherActivitySetup',
        params: { courseId: 'course-1', topicId: 'topic-1' },
        query: { new: '1' },
      })
    } finally {
      wrapper.unmount()
      replace.mockRestore()
      settings.mockRestore()
      create.mockRestore()
    }
  })
})
