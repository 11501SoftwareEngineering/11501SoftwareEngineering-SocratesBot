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

  it('可以掛載：顯示導魷、剩餘回合、回顧紀錄按鈕，立繪是正常表情', () => {
    const wrapper = mount(StoryMode, { props: base })
    expect(wrapper.text()).toContain('導魷')
    expect(wrapper.text()).toContain('剩 4 回合')
    expect(wrapper.text()).toContain('回顧紀錄')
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
    await wrapper.trigger('wheel', { deltaY: -100 })
    expect(wrapper.get('.story-now').text()).toContain('不怕')
    expect(wrapper.get('.story-after').text()).toContain('那害怕的人就不勇敢嗎？')
    expect(wrapper.get('.story-browse').text()).toContain('回顧 2 / 3')

    await wrapper.trigger('wheel', { deltaY: -100 })
    expect(wrapper.get('.story-now').text()).toContain('勇敢是什麼？')

    await wrapper.trigger('wheel', { deltaY: 100 })
    expect(wrapper.get('.story-now').text()).toContain('不怕')

    await wrapper.setProps({ draft: '我' })
    expect(wrapper.find('.story-now').exists()).toBe(false)
    expect(wrapper.find('.story-browse').exists()).toBe(false)
    wrapper.unmount()
  })

  it('在最新那句往下捲不攔，頁面照常捲動', async () => {
    const wrapper = mount(StoryMode, {
      props: { ...base, messages: [ai('勇敢是什麼？'), student('不怕')] },
    })
    const event = new WheelEvent('wheel', { deltaY: 100, cancelable: true })
    wrapper.element.dispatchEvent(event)
    expect(event.defaultPrevented).toBe(false)
    wrapper.unmount()
  })
})
