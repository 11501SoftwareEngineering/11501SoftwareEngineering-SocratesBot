import { afterEach, describe, expect, it, vi } from 'vitest'

async function load(url: string) {
  vi.resetModules()
  vi.stubEnv('VITE_GRAFANA_URL', url)
  return import('../grafana')
}

afterEach(() => vi.unstubAllEnvs())

describe('grafana', () => {
  it('有設定網址時，/grafana/ 開頭的 redirect 要整頁跳轉', async () => {
    const { grafanaUrl, isGrafanaRedirect } = await load('http://localhost:8080/grafana/')
    expect(grafanaUrl).toBe('http://localhost:8080/grafana/')
    expect(isGrafanaRedirect('/grafana/')).toBe(true)
    expect(isGrafanaRedirect('/grafana/d/ai-usage')).toBe(true)
    expect(isGrafanaRedirect('/grafana')).toBe(false)
    expect(isGrafanaRedirect('/admin')).toBe(false)
  })

  it('沒設定時不當成 Grafana（照一般站內 redirect 處理）', async () => {
    const { grafanaUrl, isGrafanaRedirect } = await load('')
    expect(grafanaUrl).toBe('')
    expect(isGrafanaRedirect('/grafana/')).toBe(false)
  })
})
