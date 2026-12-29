import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import { nextTick } from 'vue'
import AppSelect from '../AppSelect.vue'

describe('AppSelect', () => {
  it('選項的文字改變（例如切換語言）時，已選的文字跟著更新', async () => {
    const wrapper = mount(AppSelect, {
      attachTo: document.body,
      props: { label: '版本', modelValue: 0, options: [{ value: 0, label: '草稿' }] },
    })
    await nextTick()
    expect(wrapper.get('[role=combobox]').text()).toBe('草稿')
    await wrapper.setProps({ options: [{ value: 0, label: 'Draft' }] })
    expect(wrapper.get('[role=combobox]').text()).toBe('Draft')
    wrapper.unmount()
  })

  it('值不在選項裡時顯示提示文字', () => {
    const wrapper = mount(AppSelect, {
      props: { label: '年齡層', modelValue: '', options: [], placeholder: '請選擇' },
    })
    expect(wrapper.get('[role=combobox]').text()).toBe('請選擇')
    wrapper.unmount()
  })
})
