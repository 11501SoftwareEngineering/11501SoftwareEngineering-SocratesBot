import { flushPromises, mount } from '@vue/test-utils'
import { VueQueryPlugin } from '@tanstack/vue-query'
import { ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { createI18n } from 'vue-i18n'
import { aiApi } from '@/api/ai'
import { topicsApi } from '@/api/topics'
import zhTW from '@/i18n/locales/zh-TW'
import NewActivityView from '../NewActivityView.vue'

vi.mock(import('vue-router'), async (importOriginal) => ({
  ...(await importOriginal()),
  useRoute: () => ({ params: { courseId: 'course-1' } }),
  useRouter: () => ({ replace: vi.fn() }),
}))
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
    const settings = vi.spyOn(aiApi, 'settings').mockResolvedValue({} as never)
    const create = vi.spyOn(topicsApi, 'create').mockResolvedValue({ topic_id: 'topic-1' } as never)
    const i18n = createI18n({ legacy: false, locale: 'zh-TW', messages: { 'zh-TW': zhTW } })
    const wrapper = mount(NewActivityView, {
      global: {
        plugins: [VueQueryPlugin, i18n],
        stubs: { PageTitle: true, AppSelect: true, RouterLink: true },
      },
    })

    try {
      const description = wrapper.get('textarea')
      expect(description.attributes('placeholder')).toContain('想比較的做法、取捨或必要背景')
      await description.setValue('  校園午餐的食物浪費  ')
      await wrapper.get('form').trigger('submit')
      await flushPromises()
      expect(create).toHaveBeenCalledWith(
        'course-1',
        expect.objectContaining({ course_description: '校園午餐的食物浪費' }),
      )
    } finally {
      wrapper.unmount()
      settings.mockRestore()
      create.mockRestore()
    }
  })
})
