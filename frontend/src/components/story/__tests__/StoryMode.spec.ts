import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import type { DisplayMessage } from '@/composables/useDialogueSession'
import StoryMode from '../StoryMode.vue'

// jsdom 沒有 WebGL：Live2D 播放器一律載入失敗，立繪會換成 SVG 魷魚
vi.mock('@/lib/p2l/p2l.js', () => ({
  P2LPlayer: { create: () => Promise.reject(new Error('no WebGL')) },
}))

function ai(content: string, i = 1): DisplayMessage {
  return { message_id: `a${i}`, sender: 'ai', content, created_at: '2026-12-01T00:00:00Z' }
}
function student(content: string, i = 1): DisplayMessage {
  return { message_id: `s${i}`, sender: 'student', content, created_at: '2026-12-01T00:01:00Z' }
}

const base = {
  messages: [ai('你覺得勇敢是什麼？')],
  isStreaming: false,
  ending: false,
  endingText: '探究完成，正在製作報告',
  goalReached: false,
  remaining: 4,
  maxTurns: 5,
  studentName: '小明',
}

const expressionOf = (wrapper: ReturnType<typeof mount>) =>
  wrapper.get('.story-sprite').attributes('data-expression')

describe('StoryMode', () => {
  beforeEach(() => {
    // 打字機不用等動畫
    vi.stubGlobal('requestAnimationFrame', (cb: FrameRequestCallback) =>
      setTimeout(() => cb(performance.now()), 0),
    )
    vi.stubGlobal('cancelAnimationFrame', (id: number) => clearTimeout(id))
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('可以掛載：顯示導魷、剩餘回合、選單裡的紀錄按鈕，立繪是正常表情', () => {
    const wrapper = mount(StoryMode, { props: base })
    expect(wrapper.text()).toContain('導魷')
    expect(wrapper.text()).toContain('剩 4 回合')
    expect(wrapper.text()).toContain('紀錄')
    expect(expressionOf(wrapper)).toBe('normal')
    wrapper.unmount()
  })

  it('Live2D 載入失敗時換成 SVG 魷魚', async () => {
    const wrapper = mount(StoryMode, { props: base })
    await flushPromises()
    expect(wrapper.find('.story-sprite .squid').exists()).toBe(true)
    wrapper.unmount()
  })

  it('整句話放在 aria-live 區給螢幕閱讀器，打字中的文字是 aria-hidden', async () => {
    const wrapper = mount(StoryMode, { props: base })
    await flushPromises()
    expect(wrapper.get('[aria-live="polite"]').text()).toBe('導魷：你覺得勇敢是什麼？')
    expect(wrapper.get('.story-text').attributes('aria-hidden')).toBe('true')
    wrapper.unmount()
  })

  it('學生剛送出、導魷還沒回：現在這句是學生的回答，上一句是導魷的問題，表情是思考', () => {
    const wrapper = mount(StoryMode, {
      props: {
        ...base,
        isStreaming: true,
        messages: [
          ...base.messages,
          student('我覺得是不怕。'),
          { ...ai('', 2), message_id: 'reply-1', pending: true },
        ],
      },
    })
    expect(wrapper.get('.story-text').text()).toContain('小明')
    expect(wrapper.get('.story-text').text()).toContain('我覺得是不怕。')
    expect(wrapper.get('.story-prev').text()).toContain('你覺得勇敢是什麼？')
    expect(wrapper.text()).toContain('導魷在想')
    expect(expressionOf(wrapper)).toBe('thinking')
    wrapper.unmount()
  })

  it('剩 1 回合是嘟嘴、達成目標是開心、結束時顯示結束文字', async () => {
    const wrapper = mount(StoryMode, { props: { ...base, remaining: 1 } })
    expect(expressionOf(wrapper)).toBe('pout')
    await wrapper.setProps({ goalReached: true })
    expect(expressionOf(wrapper)).toBe('happy')
    await wrapper.setProps({ ending: true })
    await flushPromises()
    expect(wrapper.get('[aria-live="polite"]').text()).toContain('探究完成，正在製作報告')
    wrapper.unmount()
  })

  it('點字幕會把正在打的字一次顯示完，顯示完才出現輸入框', async () => {
    const wrapper = mount(StoryMode, { props: base })
    expect(wrapper.find('textarea').exists()).toBe(false)
    await wrapper.get('.story-sub').trigger('click')
    expect(wrapper.get('.story-text .say').text()).toBe('你覺得勇敢是什麼？')
    await flushPromises()
    expect(wrapper.find('textarea').exists()).toBe(true)
    wrapper.unmount()
  })

  it('輸入框出現時自動聚焦；觸控裝置不聚焦，不然一出現就跳出鍵盤', async () => {
    for (const coarse of [true, false]) {
      window.matchMedia = ((query: string) => ({
        matches: coarse && query === '(pointer: coarse)',
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      })) as unknown as typeof window.matchMedia
      const wrapper = mount(StoryMode, { props: base, attachTo: document.body })
      await wrapper.get('.story-sub').trigger('click')
      await flushPromises()
      expect(document.activeElement === wrapper.get('textarea').element).toBe(!coarse)
      wrapper.unmount()
    }
    delete (window as { matchMedia?: unknown }).matchMedia
  })

  it('Enter 送出、Shift+Enter 不送出；空白不能送', async () => {
    const wrapper = mount(StoryMode, { props: { ...base, draft: '' } })
    await wrapper.get('.story-sub').trigger('click')
    await flushPromises()
    const textarea = wrapper.get('textarea')
    await textarea.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send')).toBeUndefined()
    await wrapper.setProps({ draft: '勇敢是不怕' })
    await textarea.trigger('keydown', { key: 'Enter', shiftKey: true })
    expect(wrapper.emitted('send')).toBeUndefined()
    await textarea.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('send')).toEqual([['勇敢是不怕']])
    wrapper.unmount()
  })

  it('滾輪往上：上一句移到現在的位置，原本這句往下變暗；一打字就跳回最新', async () => {
    let now = 1000
    vi.spyOn(performance, 'now').mockImplementation(() => (now += 500))
    const wrapper = mount(StoryMode, {
      props: {
        ...base,
        draft: '',
        messages: [ai('勇敢是什麼？'), student('不怕'), ai('那害怕的人就不勇敢嗎？', 2)],
      },
    })
    await wrapper.get('.stage').trigger('wheel', { deltaY: -100 })
    expect(wrapper.get('.story-now').text()).toContain('不怕')
    expect(wrapper.get('.story-after').text()).toContain('那害怕的人就不勇敢嗎？')
    expect(wrapper.get('.story-browse').text()).toContain('回顧 2 / 3')

    await wrapper.get('.stage').trigger('wheel', { deltaY: -100 })
    expect(wrapper.get('.story-now').text()).toContain('勇敢是什麼？')

    await wrapper.get('.stage').trigger('wheel', { deltaY: 100 })
    expect(wrapper.get('.story-now').text()).toContain('不怕')

    await wrapper.setProps({ draft: '我' })
    expect(wrapper.find('.story-now').exists()).toBe(false)
    expect(wrapper.find('.story-browse').exists()).toBe(false)
    wrapper.unmount()
  })

  it('紀錄：按了在右邊打開，不含字幕正在顯示的那一句，上一句收起；再按一次關掉', async () => {
    const wrapper = mount(StoryMode, {
      props: {
        ...base,
        messages: [ai('勇敢是什麼？'), student('不怕'), ai('那害怕的人就不勇敢嗎？', 2)],
      },
    })
    const button = wrapper.findAll('.story-menu button').find((b) => b.text() === '紀錄')!
    expect(wrapper.find('.story-log').exists()).toBe(false)
    await button.trigger('click')
    expect(button.attributes('aria-pressed')).toBe('true')
    const items = wrapper.findAll('.story-log li').map((li) => li.text())
    expect(items).toHaveLength(2)
    expect(items[0]).toContain('勇敢是什麼？')
    expect(items[1]).toContain('不怕')
    expect(wrapper.find('.story-prev').exists()).toBe(false)
    // 在紀錄上滾輪是捲紀錄，不會讓字幕往回看
    await wrapper.get('.story-log').trigger('wheel', { deltaY: -100 })
    expect(wrapper.find('.story-browse').exists()).toBe(false)
    await button.trigger('click')
    expect(wrapper.find('.story-log').exists()).toBe(false)
    wrapper.unmount()
  })

  it('縮小／全螢幕按鈕', async () => {
    const wrapper = mount(StoryMode, { props: base })
    const button = wrapper.findAll('.story-menu button').find((b) => b.text() === '全螢幕')!
    await button.trigger('click')
    expect(wrapper.emitted('update:fullscreen')).toEqual([[true]])
    wrapper.unmount()
  })

  it('在最新那句往下捲不攔，頁面照常捲動', async () => {
    const wrapper = mount(StoryMode, {
      props: { ...base, messages: [ai('勇敢是什麼？'), student('不怕')] },
    })
    const event = new WheelEvent('wheel', { deltaY: 100, cancelable: true })
    wrapper.get('.stage').element.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
    wrapper.unmount()
  })

  it('全螢幕：搬到 body 底下鋪滿視窗、頁面不能捲，顯示題目和 toolbar；關掉就恢復', async () => {
    const wrapper = mount(StoryMode, {
      props: { ...base, fullscreen: true, title: '人工智慧的責任', error: '送出失敗' },
      slots: { toolbar: '<button class="exit">離開沉浸模式</button>' },
      attachTo: document.body,
    })
    const root = document.body.querySelector('.story-full')
    expect(root?.parentElement).toBe(document.body)
    expect(document.documentElement.style.overflow).toBe('hidden')
    expect(root?.textContent).toContain('人工智慧的責任')
    expect(root?.querySelector('.exit')).not.toBeNull()
    expect(root?.querySelector('[role="alert"]')?.textContent).toBe('送出失敗')
    expect(root?.querySelector('.stage')?.classList).toContain('full')
    await wrapper.setProps({ fullscreen: false })
    expect(document.body.querySelector('.story-full')).toBeNull()
    expect(document.documentElement.style.overflow).toBe('')
    wrapper.unmount()
  })

  it('反應表情只演一下：這句打完 4 秒後回到正常，換新的一句再演', async () => {
    vi.useFakeTimers()
    const wrapper = mount(StoryMode, {
      props: { ...base, messages: [ai('勇敢是什麼？'), student('嗯'), ai('可以多說一點嗎？', 2)] },
    })
    expect(expressionOf(wrapper)).toBe('helpless')
    await wrapper.get('.story-sub').trigger('click')
    await vi.advanceTimersByTimeAsync(3900)
    expect(expressionOf(wrapper)).toBe('helpless')
    await vi.advanceTimersByTimeAsync(200)
    expect(expressionOf(wrapper)).toBe('normal')

    await wrapper.setProps({
      messages: [...wrapper.props('messages'), student('不知道', 2), ai('沒關係，慢慢想。', 3)],
    })
    expect(expressionOf(wrapper)).toBe('helpless')
    wrapper.unmount()
    vi.useRealTimers()
  })

  it('達成目標只開心到學生再回答一次為止', async () => {
    const wrapper = mount(StoryMode, { props: base })
    await wrapper.setProps({ goalReached: true })
    expect(expressionOf(wrapper)).toBe('happy')
    await wrapper.setProps({
      messages: [...base.messages, student('我覺得勇敢是明明害怕還是去做。'), ai('還有呢？', 2)],
    })
    expect(expressionOf(wrapper)).toBe('normal')
    wrapper.unmount()
  })
})
