import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'

const fetchMock = vi.fn<typeof fetch>()
const reload = vi.fn<() => void>()

function versionResponse(version: string) {
  return new Response(JSON.stringify({ version }), { status: 200 })
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-04T00:00:00Z'))
  fetchMock.mockReset()
  reload.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  vi.stubGlobal('location', { ...window.location, reload })
  sessionStorage.clear()
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

/** 每個測試開始前，把「有新版本」的狀態清掉（狀態在模組裡，只能用重新載入模組） */
async function freshModule() {
  vi.resetModules()
  return import('../useAppVersion')
}

describe('checkVersion', () => {
  it('版本不同才顯示提示，並且用 no-store 抓 version.json', async () => {
    const mod = await freshModule()
    fetchMock.mockResolvedValue(versionResponse('bbb'))
    await mod.checkVersion(true, 'aaa')
    expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/version\.json$/), {
      cache: 'no-store',
    })
    expect(mod.hasNewVersion.value).toBe(true)
  })

  it('版本相同不提示', async () => {
    const mod = await freshModule()
    fetchMock.mockResolvedValue(versionResponse('aaa'))
    await mod.checkVersion(true, 'aaa')
    expect(mod.hasNewVersion.value).toBe(false)
  })

  it('開發模式（dev）不檢查', async () => {
    const mod = await freshModule()
    await mod.checkVersion(true, 'dev')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('抓不到或格式不對不提示', async () => {
    const mod = await freshModule()
    fetchMock.mockRejectedValueOnce(new Error('offline'))
    await mod.checkVersion(true, 'aaa')
    fetchMock.mockResolvedValueOnce(new Response('<html></html>', { status: 200 }))
    await mod.checkVersion(true, 'aaa')
    fetchMock.mockResolvedValueOnce(new Response('', { status: 404 }))
    await mod.checkVersion(true, 'aaa')
    expect(mod.hasNewVersion.value).toBe(false)
  })

  it('換頁觸發的檢查一分鐘內只做一次，定時檢查不受限', async () => {
    const mod = await freshModule()
    fetchMock.mockImplementation(async () => versionResponse('aaa'))
    await mod.checkVersion(false, 'aaa')
    await mod.checkVersion(false, 'aaa')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(61_000)
    await mod.checkVersion(false, 'aaa')
    expect(fetchMock).toHaveBeenCalledTimes(2)
    await mod.checkVersion(true, 'aaa')
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('可以關閉提示', async () => {
    const mod = await freshModule()
    fetchMock.mockResolvedValue(versionResponse('bbb'))
    await mod.checkVersion(true, 'aaa')
    mod.dismissNewVersion()
    await nextTick()
    expect(mod.hasNewVersion.value).toBe(true)
    expect(mod.newVersionDismissed.value).toBe(true)
  })
})

describe('vite:preloadError', () => {
  it('第一次自動重新整理並記下時間', async () => {
    const mod = await freshModule()
    const event = new Event('vite:preloadError', { cancelable: true })
    mod.handlePreloadError(event)
    expect(event.defaultPrevented).toBe(true)
    expect(reload).toHaveBeenCalledTimes(1)
    expect(sessionStorage.getItem(mod.PRELOAD_RELOAD_KEY)).toBe(String(Date.now()))
    expect(mod.hasNewVersion.value).toBe(false)
  })

  it('10 秒內再發生就不重新整理，改顯示新版本提示', async () => {
    const mod = await freshModule()
    mod.handlePreloadError(new Event('vite:preloadError', { cancelable: true }))
    vi.advanceTimersByTime(mod.PRELOAD_RELOAD_WINDOW - 1000)
    mod.handlePreloadError(new Event('vite:preloadError', { cancelable: true }))
    expect(reload).toHaveBeenCalledTimes(1)
    expect(mod.hasNewVersion.value).toBe(true)
  })

  it('超過 10 秒又失敗，可以再自動重新整理一次', async () => {
    const mod = await freshModule()
    mod.handlePreloadError(new Event('vite:preloadError', { cancelable: true }))
    vi.advanceTimersByTime(mod.PRELOAD_RELOAD_WINDOW + 1)
    mod.handlePreloadError(new Event('vite:preloadError', { cancelable: true }))
    expect(reload).toHaveBeenCalledTimes(2)
  })
})

