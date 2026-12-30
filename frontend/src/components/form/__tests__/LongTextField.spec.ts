import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import LongTextField from '@/components/form/LongTextField.vue'

const mounted: VueWrapper[] = []

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
})

function mountField(props: Record<string, unknown>) {
  const wrapper = mount(LongTextField, {
    props: { label: 'Overview', inputId: 'field', ...props },
  })
  mounted.push(wrapper)
  return wrapper
}

function tabButton(wrapper: VueWrapper, text: string) {
  const button = wrapper.findAll('button').find((item) => item.text() === text)
  if (!button) throw new Error(`no tab named ${text}`)
  return button
}

describe('LongTextField markdown modes', () => {
  it('offers Markdown and rich editor tabs with the rich editor selected first', async () => {
    const wrapper = mountField({ modelValue: '', markdown: true })
    expect(wrapper.findAll('[role="group"] button').map((button) => button.text())).toEqual([
      '純文字編輯',
      'Markdown 編輯',
    ])
    expect(tabButton(wrapper, 'Markdown 編輯').attributes('aria-pressed')).toBe('true')
    expect(tabButton(wrapper, '純文字編輯').attributes('aria-pressed')).toBe('false')
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror').exists()).toBe(true), {
      timeout: 10000,
    })
  })

  it('renders the markdown in the rich editor by default', async () => {
    const wrapper = mountField({ modelValue: '**bold** text', markdown: true })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror strong').text()).toBe('bold'), {
      timeout: 10000,
    })
  })

  it('stores the raw markdown typed in source mode', async () => {
    const wrapper = mountField({ modelValue: '', markdown: true })
    await tabButton(wrapper, '純文字編輯').trigger('click')
    await wrapper.find('textarea').setValue('**bold** text')
    expect(wrapper.emitted('update:modelValue')).toEqual([['**bold** text']])
  })

  it('keeps the raw text when switching from source back to the rich editor', async () => {
    const wrapper = mountField({ modelValue: 'text', markdown: true })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror').exists()).toBe(true), {
      timeout: 10000,
    })
    await tabButton(wrapper, '純文字編輯').trigger('click')
    expect(wrapper.find('textarea').attributes('style')).not.toContain('display: none')
    expect(wrapper.find('textarea').element.value).toBe('text')
    await tabButton(wrapper, 'Markdown 編輯').trigger('click')
    expect(wrapper.find('.ProseMirror').isVisible()).toBe(true)
    expect(wrapper.find('textarea').attributes('style')).toContain('display: none')
  })

  it('renders a disabled markdown field as read-only text without tabs', () => {
    const wrapper = mountField({ modelValue: '**bold**', markdown: true, disabled: true })
    expect(wrapper.find('[role="group"]').exists()).toBe(false)
    expect(wrapper.find('textarea').exists()).toBe(false)
    expect(wrapper.find('strong').text()).toBe('bold')
  })

  it('renders only the rendered markdown on a read-only field', () => {
    const wrapper = mountField({ modelValue: '**bold**', markdown: true, readonly: true })
    expect(wrapper.find('[role="group"]').exists()).toBe(false)
    expect(wrapper.find('strong').text()).toBe('bold')
  })

  it('has no tabs on a plain textarea field', () => {
    const wrapper = mountField({ modelValue: 'plain' })
    expect(wrapper.find('[role="group"]').exists()).toBe(false)
    expect(wrapper.find('textarea').exists()).toBe(true)
  })
})
