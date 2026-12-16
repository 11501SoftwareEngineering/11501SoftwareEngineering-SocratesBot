import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h, nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import ImmersiveToggle from '@/components/story/ImmersiveToggle.vue'
import { IMMERSIVE_KEY, IMMERSIVE_MEDIA, useImmersiveMode } from '../useImmersiveMode'

/** 假的 matchMedia：橫放（寬比高大）而且至少 640px 寬時符合沉浸模式的條件 */
function mockViewport(width: number, height = 720) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn<(query: string) => Partial<MediaQueryList>>((query) => ({
      matches: query === IMMERSIVE_MEDIA ? width > height && width >= 640 : false,
      media: query,
      addEventListener: vi.fn<MediaQueryList['addEventListener']>(),
      removeEventListener: vi.fn<MediaQueryList['removeEventListener']>(),
      addListener: vi.fn<MediaQueryList['addListener']>(),
      removeListener: vi.fn<MediaQueryList['removeListener']>(),
    })),
  )
}

function setup() {
  let mode!: ReturnType<typeof useImmersiveMode>
  const wrapper = mount(
    defineComponent({
      setup() {
        mode = useImmersiveMode()
        return () => h('div')
      },
    }),
  )
  return { mode, wrapper }
}

describe('useImmersiveMode', () => {
  beforeEach(() => localStorage.clear())
  afterEach(() => vi.unstubAllGlobals())

  it('預設關閉，打開後記在 localStorage，下次進來還是開著', async () => {
    mockViewport(1280)
    const first = setup()
    expect(first.mode.enabled.value).toBe(false)
    expect(first.mode.active.value).toBe(false)
    first.mode.enabled.value = true
    await nextTick()
    expect(localStorage.getItem(IMMERSIVE_KEY)).toBe('1')
    first.wrapper.unmount()

    const second = setup()
    expect(second.mode.enabled.value).toBe(true)
    expect(second.mode.active.value).toBe(true)
    second.mode.enabled.value = false
    await nextTick()
    expect(localStorage.getItem(IMMERSIVE_KEY)).toBe('0')
  })

  it('手機轉橫向（844×390）可以用', () => {
    localStorage.setItem(IMMERSIVE_KEY, '1')
    mockViewport(844, 390)
    const { mode } = setup()
    expect(mode.available.value).toBe(true)
    expect(mode.active.value).toBe(true)
  })

  it('螢幕是直的時不提供，即使之前開過也用一般聊天畫面', () => {
    localStorage.setItem(IMMERSIVE_KEY, '1')
    mockViewport(390, 844)
    const { mode } = setup()
    expect(mode.enabled.value).toBe(true)
    expect(mode.available.value).toBe(false)
    expect(mode.active.value).toBe(false)
  })

  it('localStorage 不能用時不會壞掉', () => {
    mockViewport(1280)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied')
    })
    const { mode } = setup()
    expect(mode.enabled.value).toBe(false)
    expect(() => (mode.enabled.value = true)).not.toThrow()
    vi.restoreAllMocks()
  })
})

describe('ImmersiveToggle', () => {
  it('是開關：顯示「沉浸模式」，點一下切換並更新 v-model', async () => {
    const wrapper = mount(ImmersiveToggle, {
      props: {
        modelValue: false,
        'onUpdate:modelValue': (v: boolean) => wrapper.setProps({ modelValue: v }),
      },
    })
    const button = wrapper.get('button[role="switch"]')
    expect(button.text()).toContain('沉浸模式')
    expect(button.attributes('aria-checked')).toBe('false')
    await button.trigger('click')
    expect(button.attributes('aria-checked')).toBe('true')
  })

  it('螢幕是直的（unavailable）時變灰、按了不會切換，旁邊提示轉成橫向', async () => {
    const wrapper = mount(ImmersiveToggle, { props: { modelValue: true, unavailable: true } })
    const button = wrapper.get('button[role="switch"]')
    expect(button.attributes('aria-checked')).toBe('false')
    expect(button.attributes('aria-disabled')).toBe('true')
    expect(wrapper.text()).toContain('轉成橫向就能使用')
    await button.trigger('click')
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
  })
})
