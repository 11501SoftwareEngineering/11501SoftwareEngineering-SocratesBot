import { afterEach, describe, expect, it } from 'vitest'
import { AxiosError, type AxiosAdapter } from 'axios'
import { apiClient } from '@/api/client'
import { clearMaintenance, isMaintenanceResponse, maintenance } from '@/api/serviceStatus'
import { createPinia, setActivePinia } from 'pinia'

/** 假的 adapter：讓 apiClient 收到指定的狀態碼與內容 */
function respondWith(status: number, data: unknown): AxiosAdapter {
  return async (config) => {
    const error = new AxiosError('Request failed', AxiosError.ERR_BAD_RESPONSE)
    error.config = config
    error.response = { config, data, headers: {}, status, statusText: '' }
    throw error
  }
}

async function request(status: number, data: unknown) {
  setActivePinia(createPinia())
  await apiClient.get('/courses', { adapter: respondWith(status, data) }).catch(() => undefined)
}

afterEach(() => clearMaintenance())

describe('isMaintenanceResponse', () => {
  it('502 與 503 maintenance 算，其他不算', () => {
    expect(isMaintenanceResponse(502, '<html>Bad Gateway</html>')).toBe(true)
    expect(isMaintenanceResponse(503, { detail: 'maintenance' })).toBe(true)
    expect(isMaintenanceResponse(503, { status: 'error' })).toBe(false)
    expect(isMaintenanceResponse(503, undefined)).toBe(false)
    expect(isMaintenanceResponse(500, { detail: 'maintenance' })).toBe(false)
    expect(isMaintenanceResponse(undefined, null)).toBe(false)
  })

  it('treats a 502 with a backend JSON detail as an application error', () => {
    expect(isMaintenanceResponse(502, { detail: 'Model call failed' })).toBe(false)
    expect(isMaintenanceResponse(502, { detail: '' })).toBe(false)
  })
})

describe('apiClient 攔截器', () => {
  it('收到 503 maintenance 會顯示系統更新中', async () => {
    await request(503, { detail: 'maintenance' })
    expect(maintenance.value).toBe(true)
  })

  it('收到 502 會顯示系統更新中', async () => {
    await request(502, '')
    expect(maintenance.value).toBe(true)
  })

  it('does not show maintenance for a 502 carrying a backend detail', async () => {
    await request(502, { detail: 'Model call failed' })
    expect(maintenance.value).toBe(false)
  })

  it('其他 503（例如健康檢查異常）不會', async () => {
    await request(503, { detail: 'Service Unavailable' })
    expect(maintenance.value).toBe(false)
  })

  it('500 與 404 不會', async () => {
    await request(500, { detail: 'maintenance' })
    await request(404, { detail: 'Not found' })
    expect(maintenance.value).toBe(false)
  })
})
