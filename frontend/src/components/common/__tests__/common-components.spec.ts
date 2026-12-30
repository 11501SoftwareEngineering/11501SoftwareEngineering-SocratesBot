import { describe, it, expect, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import SearchInput from '../SearchInput.vue'
import ListCard from '../ListCard.vue'
import NewsCard from '../NewsCard.vue'
import QueryState from '../QueryState.vue'
import ChatInput from '../ChatInput.vue'
import AppCheckbox from '../AppCheckbox.vue'
import FormDialog from '../FormDialog.vue'
import ConfirmDialog from '../ConfirmDialog.vue'
import CopyButton from '../CopyButton.vue'
import FormField from '../FormField.vue'
import TabNav from '../TabNav.vue'
import DonutChart from '@/components/report/DonutChart.vue'
import { Input } from '@/components/ui/input'
import { setLocale } from '@/i18n'

const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:p(.*)*', component: { template: '<div />' } }],
})

describe('SearchInput', () => {
  it('點清除鈕或按 Esc 會清空內容', async () => {
    const wrapper = mount(SearchInput, {
      props: {
        modelValue: '王',
        'onUpdate:modelValue': (v: string) => wrapper.setProps({ modelValue: v }),
      },
    })
    await wrapper.find('button[aria-label="清除搜尋"]').trigger('click')
    expect(wrapper.props('modelValue')).toBe('')

    await wrapper.setProps({ modelValue: '林' })
    await wrapper.find('input').trigger('keydown', { key: 'Escape' })
    expect(wrapper.props('modelValue')).toBe('')
  })

  it('沒有內容時清除鈕停用，而且有給螢幕報讀器的 label', () => {
    const wrapper = mount(SearchInput, { props: { label: '搜尋老師' } })
    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    expect(wrapper.find('input').attributes('aria-label')).toBe('搜尋老師')
  })
})

describe('ListCard', () => {
  it('顯示標題、說明和按鈕', () => {
    const wrapper = mount(ListCard, {
      props: { title: '帳號：wang', description: '王老師' },
      slots: { actions: '<button>刪除</button>' },
    })
    expect(wrapper.text()).toContain('帳號：wang')
    expect(wrapper.text()).toContain('王老師')
    expect(wrapper.text()).toContain('刪除')
  })

  it('傳入 to 時標題變成連結', () => {
    const wrapper = mount(ListCard, {
      props: { title: '哲學概論', to: '/student/courses/c1' },
      global: { plugins: [router] },
    })
    expect(wrapper.find('a').attributes('href')).toBe('/student/courses/c1')
  })

  it('expandable 時點標題可以展開和收合', async () => {
    const wrapper = mount(ListCard, {
      props: {
        title: '哲學概論',
        expandable: true,
        expanded: false,
        'onUpdate:expanded': (v: boolean) => wrapper.setProps({ expanded: v }),
      },
      slots: { details: '<p>學生帳號 s001</p>' },
    })
    expect(wrapper.text()).not.toContain('s001')
    await wrapper.find('button').trigger('click')
    expect(wrapper.text()).toContain('s001')
    expect(wrapper.find('button').attributes('aria-expanded')).toBe('true')
  })
})

describe('NewsCard', () => {
  it('日期用台北時區顯示，點標題切換展開', async () => {
    const wrapper = mount(NewsCard, {
      props: {
        title: '公告',
        content: '內文',
        date: '2026-10-22T20:00:00Z',
        expanded: false,
        'onUpdate:expanded': (v: boolean) => wrapper.setProps({ expanded: v }),
      },
    })
    expect(wrapper.find('time').text()).toBe('2026-10-23')
    expect(wrapper.find('p').classes()).toContain('line-clamp-1')
    await wrapper.find('button').trigger('click')
    expect(wrapper.find('p').classes()).not.toContain('line-clamp-1')
  })
})

describe('QueryState', () => {
  it('依序顯示載入中、錯誤、空資料、內容', async () => {
    const wrapper = mount(QueryState, {
      props: { loading: true },
      slots: { default: '<p>資料</p>' },
    })
    expect(wrapper.find('[role="status"]').exists()).toBe(true)

    await wrapper.setProps({
      loading: false,
      error: { isAxiosError: true, response: { data: { detail: '非管理員無權存取' } } },
    })
    expect(wrapper.find('[role="alert"]').text()).toContain('非管理員無權存取')

    await wrapper.setProps({ error: null, empty: true, emptyText: '目前沒有老師' })
    expect(wrapper.text()).toContain('目前沒有老師')

    await wrapper.setProps({ empty: false })
    expect(wrapper.text()).toContain('資料')
  })

  it('按重新載入會觸發 retry', async () => {
    const wrapper = mount(QueryState, { props: { error: new Error('x') } })
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('retry')).toHaveLength(1)
  })
})

describe('ChatInput', () => {
  it('有內容時送出，送出內容會去掉前後空白', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '  我覺得是公平  ' } })
    await wrapper.find('form').trigger('submit')
    expect(wrapper.emitted('send')?.[0]).toEqual(['我覺得是公平'])
  })

  it('連續對話倒數：輸入框底下出現倒數條，點輸入框發出 interrupt；沒在聽時點了不會', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '我覺得' } })
    expect(wrapper.find('[data-auto-send]').exists()).toBe(false)
    await wrapper.find('textarea').trigger('pointerdown')
    expect(wrapper.emitted('interrupt')).toBeUndefined()

    await wrapper.setProps({ recording: true, countdown: 1, countdownMs: 1200 })
    const bar = wrapper.find('[data-auto-send]')
    expect(bar.exists()).toBe(true)
    expect(bar.attributes('style')).toContain('animation-duration: 1200ms')
    await wrapper.find('textarea').trigger('pointerdown')
    expect(wrapper.emitted('interrupt')).toHaveLength(1)
  })

  it('連續對話中導魷在唸（沒收音）：麥克風還是亮著，按了可以停', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '', voiceOn: true } })
    const mic = wrapper.find('button[aria-pressed]')
    expect(mic.attributes('aria-pressed')).toBe('true')
    expect(mic.attributes('aria-label')).toBe('停止語音輸入')
    await mic.trigger('click')
    expect(wrapper.emitted('mic')).toHaveLength(1)
  })

  it('空白、回覆中、回合用完時不能送出', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '   ' } })
    await wrapper.find('form').trigger('submit')
    await wrapper.setProps({ modelValue: '內容', sending: true })
    await wrapper.find('form').trigger('submit')
    await wrapper.setProps({ sending: false, remaining: 0, total: 5 })
    await wrapper.find('form').trigger('submit')
    expect(wrapper.emitted('send')).toBeUndefined()
    expect(wrapper.text()).toContain('剩餘回合數：0/5')
  })

  it('Enter 送出；Shift+Enter 換行、輸入法選字中的 Enter 不送出', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '第一行\n第二行' } })
    const textarea = wrapper.find('textarea')
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: true })
    await textarea.trigger('keydown', { key: 'Enter', isComposing: true })
    await textarea.trigger('keydown', { key: 'Enter', keyCode: 229 })
    expect(wrapper.emitted('send')).toBeUndefined()
    await textarea.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send')?.[0]).toEqual(['第一行\n第二行'])
  })
})

describe('ChatInput 手感動畫', () => {
  it('Enter 送出時照常送出、按鈕沒有多出漣漪元素（jsdom 不跑動畫）', async () => {
    const wrapper = mount(ChatInput, { props: { modelValue: '你好', remaining: 3, total: 5 } })
    await wrapper.find('textarea').trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send')?.[0]).toEqual(['你好'])
    expect(wrapper.find('button[type="submit"]').element.children).toHaveLength(1)
  })

  it('剩餘回合數減少後徽章顯示新的數字，也只有一份給報讀器的文字', async () => {
    const wrapper = mount(ChatInput, { props: { remaining: 3, total: 5 } })
    expect(wrapper.find('[aria-live]').text()).toContain('剩餘回合數：3/5')
    await wrapper.setProps({ remaining: 2 })
    expect(wrapper.find('[aria-live]').text()).toContain('剩餘回合數：2/5')
    expect(wrapper.find('[aria-live]').text()).not.toContain('3')
  })
})

describe('ConfirmDialog bouncy', () => {
  it('bouncy 的對話框照常開啟，按確認會送出 confirm', async () => {
    const wrapper = mount(ConfirmDialog, {
      props: { title: '心滿意足', open: true, bouncy: true, confirmText: '結束' },
      attachTo: document.body,
    })
    await new Promise((r) => setTimeout(r))
    expect(document.body.textContent).toContain('心滿意足')
    const confirm = [...document.body.querySelectorAll('button')].find(
      (b) => b.textContent?.trim() === '結束',
    )
    confirm?.click()
    expect(wrapper.emitted('confirm')).toHaveLength(1)
    wrapper.unmount()
  })
})

describe('AppCheckbox', () => {
  it('點擊會切換勾選狀態', async () => {
    const wrapper = mount(AppCheckbox, {
      props: {
        modelValue: false,
        'onUpdate:modelValue': (v: boolean) => wrapper.setProps({ modelValue: v }),
        label: '匿名分享',
      },
    })
    await wrapper.find('input').setValue(true)
    expect(wrapper.props('modelValue')).toBe(true)
    // label 用 for / id 綁到 checkbox，點文字也能切換、螢幕報讀器會唸出文字
    const input = wrapper.find('input')
    expect(wrapper.find('label').attributes('for')).toBe(input.attributes('id'))
    expect(wrapper.find('label').text()).toBe('匿名分享')
  })
})

describe('FormDialog', () => {
  it('沒給按鈕文字時用目前語言的「取消／新增」', async () => {
    const wrapper = mount(FormDialog, {
      props: { title: 'T', open: true },
      attachTo: document.body,
    })
    await new Promise((r) => setTimeout(r))
    expect(document.body.textContent).toContain('取消')
    expect(document.body.textContent).toContain('新增')
    await setLocale('en')
    await wrapper.vm.$nextTick()
    expect(document.body.textContent).toContain('Cancel')
    await setLocale('zh-TW')
    wrapper.unmount()
  })
})

describe('TabNav', () => {
  const items = [
    { key: 'a', label: '個人報告' },
    { key: 'b', label: '全班摘要' },
  ]

  it('量不到分頁位置（jsdom）時，目前分頁仍有自己的粗底線', async () => {
    const wrapper = mount(TabNav, { props: { items, label: '報告', modelValue: 'a' } })
    const tabs = wrapper.findAll('button')
    expect(wrapper.find('[data-tab-indicator]').exists()).toBe(false)
    expect(tabs[0]!.classes()).toContain('after:bg-foreground')
    await tabs[1]!.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toEqual([['b']])
    await wrapper.setProps({ modelValue: 'b' })
    expect(tabs[1]!.attributes('aria-pressed')).toBe('true')
    expect(tabs[1]!.classes()).toContain('after:bg-foreground')
    expect(tabs[0]!.classes()).not.toContain('after:bg-foreground')
  })

  it('量得到的時候改用一條滑動的粗底線，放在目前分頁下面', async () => {
    const width = vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(120)
    const left = vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (
      this: HTMLElement,
    ) {
      return this.dataset.tabKey === 'b' ? 124 : 4
    })
    const wrapper = mount(TabNav, { props: { items, label: '報告', modelValue: 'a' } })
    await wrapper.vm.$nextTick()
    const indicator = wrapper.find('[data-tab-indicator]')
    expect(indicator.attributes('style')).toContain('left: 4px')
    expect(indicator.attributes('style')).toContain('width: 120px')
    expect(wrapper.findAll('button')[0]!.classes()).not.toContain('after:bg-foreground')
    await wrapper.setProps({ modelValue: 'b' })
    await new Promise((r) => setTimeout(r))
    expect(wrapper.find('[data-tab-indicator]').attributes('style')).toContain('left: 124px')
    width.mockRestore()
    left.mockRestore()
  })
})

describe('FormField', () => {
  it('出現錯誤訊息時照常顯示，輸入框標成 aria-invalid（搖動在 jsdom 略過）', async () => {
    const wrapper = mount(FormField, {
      props: { label: '帳號' },
      slots: {
        default: `<template #default="field"><input v-bind="field" /></template>`,
      },
    })
    await wrapper.setProps({ error: '請輸入帳號' })
    expect(wrapper.find('[role="alert"]').text()).toBe('請輸入帳號')
    expect(wrapper.find('input').attributes('aria-invalid')).toBe('true')
    expect(wrapper.find('input').attributes('style')).toBeUndefined()
    await wrapper.setProps({ error: '' })
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
  })
})

describe('Input 聚焦樣式', () => {
  it('聚焦時加主色光環，不浮起來', () => {
    const wrapper = mount(Input)
    const classes = wrapper.find('input').classes()
    expect(classes).toContain('focus-visible:ring-[3px]')
    expect(classes).toContain('focus-visible:ring-ring/50')
    expect(classes.some((c) => c.includes('translate-y') || c.includes('shadow-lift'))).toBe(false)
  })
})

describe('CopyButton', () => {
  it('複製完成換成打勾、唸出完成文字（圖示彈出在 jsdom 略過）', async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve())
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const wrapper = mount(CopyButton, {
      props: { text: 'ABC123', label: '複製代碼', doneLabel: '已複製' },
    })
    await wrapper.find('button').trigger('click')
    await new Promise((r) => setTimeout(r))
    expect(writeText).toHaveBeenCalledWith('ABC123')
    expect(wrapper.find('button').attributes('aria-label')).toBe('已複製')
    expect(wrapper.find('[aria-live]').text()).toBe('已複製')
    vi.unstubAllGlobals()
  })
})

describe('DonutChart', () => {
  it('每一段的長度照人數比例，中間是總人數（畫出動畫在 jsdom 直接是完成的樣子）', () => {
    const wrapper = mount(DonutChart, { props: { counts: [1, 3], total: 4, label: '分布' } })
    const C = 2 * Math.PI * 40
    const segments = wrapper.findAll('[data-segment]')
    expect(segments).toHaveLength(2)
    expect(segments[0]!.attributes('stroke-dasharray')).toBe(`${C / 4} ${C - C / 4}`)
    expect(wrapper.find('figcaption').text()).toBe('4')
  })

  it('clicking a segment selects it only when selectable, and clicking it again clears it', async () => {
    const wrapper = mount(DonutChart, { props: { counts: [1, 3], total: 4, label: '分布' } })
    const second = () => wrapper.findAll('[data-segment]')[1]!
    await second().trigger('click')
    expect(wrapper.emitted('update:selected')).toBeUndefined()

    await wrapper.setProps({ selectable: true })
    await second().trigger('click')
    await wrapper.setProps({ selected: 1 })
    await second().trigger('click')
    expect(wrapper.emitted('update:selected')).toEqual([[1], [null]])
  })
})
