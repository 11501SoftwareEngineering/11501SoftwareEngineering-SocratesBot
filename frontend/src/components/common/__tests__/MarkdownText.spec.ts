import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import MarkdownText from '@/components/common/MarkdownText.vue'

describe('MarkdownText', () => {
  it('renders bold text and list items as elements', () => {
    const wrapper = mount(MarkdownText, { props: { text: '**重點**\n\n- 第一點\n- 第二點' } })
    expect(wrapper.find('strong').text()).toBe('重點')
    expect(wrapper.findAll('li')).toHaveLength(2)
  })

  it('shows raw HTML as plain text', () => {
    const wrapper = mount(MarkdownText, {
      props: { text: '<img src="x" onerror="alert(1)">' },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.text()).toContain('<img')
  })

  it('keeps single newlines as line breaks within a paragraph', () => {
    const wrapper = mount(MarkdownText, { props: { text: '第一行\n第二行' } })
    expect(wrapper.findAll('p')).toHaveLength(1)
    expect(wrapper.find('br').exists()).toBe(true)
  })

  it('drops links with an unsafe protocol', () => {
    const wrapper = mount(MarkdownText, { props: { text: '[click](javascript:alert(1))' } })
    expect(wrapper.find('a').exists()).toBe(false)
    expect(wrapper.text()).toContain('click')
  })
})
