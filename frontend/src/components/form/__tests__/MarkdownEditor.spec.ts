import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'
import { type Editor, editorViewCtx } from '@milkdown/kit/core'
import MarkdownEditor from '@/components/form/MarkdownEditor.vue'

const mounted: VueWrapper[] = []

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
})

function viewOf(wrapper: { vm: unknown }) {
  const { editor } = wrapper.vm as unknown as { editor: Editor }
  return editor.action((ctx) => ctx.get(editorViewCtx))
}

async function mountEditor(props: {
  modelValue: string
  disabled?: boolean
  maxlength?: number
  placeholder?: string
}) {
  const wrapper = mount(MarkdownEditor, { props: { label: 'Test', ...props } })
  mounted.push(wrapper)
  await vi.waitFor(() => expect(wrapper.find('.ProseMirror').exists()).toBe(true))
  return wrapper
}

describe('MarkdownEditor', () => {
  it('renders the markdown it is given', async () => {
    const wrapper = await mountEditor({ modelValue: '**bold** text' })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror strong').text()).toBe('bold'))
  })

  it('is not editable and has no textbox role when disabled', async () => {
    const wrapper = await mountEditor({ modelValue: 'fixed', disabled: true })
    const editable = wrapper.find('.ProseMirror')
    expect(editable.attributes('contenteditable')).toBe('false')
    expect(editable.attributes('role')).toBeUndefined()
  })

  it('drops the textbox role when it becomes disabled', async () => {
    const wrapper = await mountEditor({ modelValue: 'text' })
    expect(wrapper.find('.ProseMirror').attributes('role')).toBe('textbox')
    await wrapper.setProps({ disabled: true })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror').attributes('role')).toBeUndefined())
  })

  it('links the textbox to its id, description, and error state', async () => {
    const wrapper = mount(MarkdownEditor, {
      props: {
        label: 'Test',
        modelValue: '',
        id: 'field',
        describedBy: 'field-foot',
        invalid: true,
      },
    })
    mounted.push(wrapper)
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror').exists()).toBe(true))
    const editable = wrapper.find('.ProseMirror')
    expect(editable.attributes('id')).toBe('field')
    expect(editable.attributes('aria-describedby')).toBe('field-foot')
    expect(editable.attributes('aria-invalid')).toBe('true')
  })

  it('shows external value changes without emitting them back', async () => {
    const wrapper = await mountEditor({ modelValue: 'old' })
    await wrapper.setProps({ modelValue: '## new' })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror h2').text()).toBe('new'))
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })

  it('shows a value that changes before the editor is ready', async () => {
    const wrapper = mount(MarkdownEditor, { props: { label: 'Test', modelValue: 'old' } })
    mounted.push(wrapper)
    await wrapper.setProps({ modelValue: '## new' })
    await vi.waitFor(() => expect(wrapper.find('.ProseMirror h2').text()).toBe('new'))
  })

  it('shows the placeholder while empty', async () => {
    const wrapper = await mountEditor({ modelValue: '', placeholder: 'Describe the course' })
    expect(wrapper.find('.ProseMirror p').attributes('data-placeholder')).toBe(
      'Describe the course',
    )
  })

  it('blocks typing past maxlength in the editor', async () => {
    const wrapper = await mountEditor({ modelValue: 'aaaa', maxlength: 4 })
    const view = viewOf(wrapper)
    view.dispatch(view.state.tr.insertText('b'))
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(wrapper.find('.ProseMirror').text()).toBe('aaaa')
  })

  it('stores empty paragraphs without a break tag', async () => {
    const wrapper = await mountEditor({ modelValue: 'a' })
    const view = viewOf(wrapper)
    view.dispatch(view.state.tr.split(view.state.doc.content.size - 1))
    view.dispatch(view.state.tr.split(view.state.doc.content.size - 1))
    const emitted = wrapper.emitted('update:modelValue') ?? []
    expect(emitted.every(([value]) => value === 'a')).toBe(true)
  })

  it('allows typing within maxlength in the editor', async () => {
    const wrapper = await mountEditor({ modelValue: 'aaaa', maxlength: 6 })
    const view = viewOf(wrapper)
    view.dispatch(view.state.tr.insertText('b'))
    expect(wrapper.emitted('update:modelValue')).toBeDefined()
    expect(wrapper.find('.ProseMirror').text()).toHaveLength(5)
  })
})
