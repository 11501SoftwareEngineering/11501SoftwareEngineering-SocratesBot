import { flushPromises, mount } from '@vue/test-utils'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { createI18n } from 'vue-i18n'
import { createMemoryHistory, createRouter } from 'vue-router'
import { aiApi } from '@/api/ai'
import { topicsApi } from '@/api/topics'
import LongTextField from '@/components/form/LongTextField.vue'
import zhTW from '@/i18n/locales/zh-TW'
import NewActivityView from '../NewActivityView.vue'

const course = vi.hoisted(() => ({ value: undefined as unknown }))
vi.mock('@/composables/useCourse', () => ({ useCourse: () => ({ data: ref(course.value) }) }))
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
    const settings = vi
      .spyOn(aiApi, 'settings')
      .mockResolvedValue({ default_model: { id: 'mine/model', name: 'x' } } as never)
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
      // 模型由後端用課程建立者的預設；送自己的會讓共同授課老師被拒絕
      expect(create.mock.calls[0]?.[1]).not.toHaveProperty('model_id')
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

  it.each([
    // 建立者本人：可以去設定自己的 key
    { my_role: 'teacher', configured: false, link: true, text: '你還沒有設定 API 金鑰' },
    // 共同授課老師、助教：自己有沒有 key 都跟這門課無關
    { my_role: 'teacher', configured: true, link: false, text: '課程老師還沒有設定 API 金鑰' },
    { my_role: 'ta', configured: false, link: false, text: '課程老師還沒有設定 API 金鑰' },
  ])('blocks $my_role when the course has no key', async ({ my_role, configured, link, text }) => {
    course.value = { name: 'c', my_role, ai_key_configured: false }
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/:courseId', component: NewActivityView }],
    })
    await router.push('/course-1')
    const settings = vi.spyOn(aiApi, 'settings').mockResolvedValue({ configured } as never)
    const create = vi.spyOn(topicsApi, 'create').mockResolvedValue({ topic_id: 't' } as never)
    const i18n = createI18n({ legacy: false, locale: 'zh-TW', messages: { 'zh-TW': zhTW } })
    const wrapper = mount(NewActivityView, {
      global: {
        plugins: [[VueQueryPlugin, { queryClient: new QueryClient() }], i18n, router],
        stubs: { PageTitle: true, AppSelect: true, RouterLink: true },
      },
    })
    try {
      await flushPromises()
      expect(wrapper.text()).toContain(text)
      expect(wrapper.find('router-link-stub').exists()).toBe(link)
      expect(wrapper.get('button[type=submit]').attributes('disabled')).toBeDefined()
      await wrapper.get('textarea').setValue('描述')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(create).not.toHaveBeenCalled()
    } finally {
      wrapper.unmount()
      course.value = undefined
      settings.mockRestore()
      create.mockRestore()
    }
  })
})
