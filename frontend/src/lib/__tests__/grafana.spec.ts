import { afterEach, describe, expect, it, vi } from 'vitest'

async function load(url: string) {
  vi.resetModules()
  vi.stubEnv('VITE_GRAFANA_URL', url)
  return import('../grafana')
}

afterEach(() => vi.unstubAllEnvs())

describe('grafana', () => {
  it('網址來自 VITE_GRAFANA_URL', async () => {
    const { grafanaUrl } = await load('http://localhost:8080/grafana/')
    expect(grafanaUrl).toBe('http://localhost:8080/grafana/')
  })

  it('沒設定時是空字串（不顯示連結）', async () => {
    const { grafanaUrl } = await load('')
    expect(grafanaUrl).toBe('')
  })
})
