import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import axios from 'axios'
import { clearMaintenance, maintenance, reportMaintenance } from '@/api/serviceStatus'
import { queryClient } from '@/queryClient'
import {
  HEALTH_POLL_INTERVAL,
  startPolling,
  stopPolling,
  useServiceStatus,
} from '../useServiceStatus'
import { createApp, nextTick } from 'vue'

function mountWatcher() {
  const app = createApp({
    setup() {
      useServiceStatus()
      return () => null
    },
  })
  app.mount(document.createElement('div'))
  return app
}

describe('useServiceStatus 輪詢', () => {
  const get = vi.spyOn(axios, 'get')
  const refetch = vi.spyOn(queryClient, 'refetchQueries')

  beforeEach(() => {
    vi.useFakeTimers()
    get.mockReset()
    refetch.mockReset().mockResolvedValue()
  })
  afterEach(() => {
    stopPolling()
    clearMaintenance()
    vi.useRealTimers()
  })

  it('每 15 秒打一次 /health，恢復（200）後清除提示、停止輪詢並重抓畫面上的查詢', async () => {
    get.mockResolvedValueOnce({ status: 503 }).mockResolvedValue({ status: 200 })
    const app = mountWatcher()
    reportMaintenance()
    await nextTick()

    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL)
    expect(get).toHaveBeenCalledTimes(1)
    expect(get.mock.calls[0]?.[0]).toMatch(/\/api\/v1\/health$/)
    expect(maintenance.value).toBe(true)
    expect(refetch).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL)
    expect(get).toHaveBeenCalledTimes(2)
    expect(maintenance.value).toBe(false)
    expect(refetch).toHaveBeenCalledWith({ type: 'active' })

    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL * 3)
    expect(get).toHaveBeenCalledTimes(2)
    app.unmount()
  })

  it('連線失敗視為還沒恢復，提示繼續顯示', async () => {
    get.mockRejectedValue(new Error('Network Error'))
    const app = mountWatcher()
    reportMaintenance()
    await nextTick()
    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL * 2)
    expect(get).toHaveBeenCalledTimes(2)
    expect(maintenance.value).toBe(true)
    app.unmount()
  })

  it('重複啟動只會有一個輪詢，App 卸載時停止', async () => {
    get.mockResolvedValue({ status: 503 })
    startPolling()
    startPolling()
    const app = mountWatcher()
    reportMaintenance()
    await nextTick()
    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL)
    expect(get).toHaveBeenCalledTimes(1)
    app.unmount()
    await vi.advanceTimersByTimeAsync(HEALTH_POLL_INTERVAL * 3)
    expect(get).toHaveBeenCalledTimes(1)
  })
})
