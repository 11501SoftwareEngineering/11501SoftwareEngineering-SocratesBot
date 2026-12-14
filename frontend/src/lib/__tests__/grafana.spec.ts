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

describe('grafanaDashboardUrl', () => {
  it('links a dashboard with its variables', async () => {
    const { grafanaDashboardUrl } = await load('/grafana/')
    expect(grafanaDashboardUrl('incident-analysis', { trace_id: 'abc' })).toBe(
      '/grafana/d/incident-analysis?var-trace_id=abc',
    )
  })

  it('adds the missing slash after the base URL', async () => {
    const { grafanaDashboardUrl } = await load('http://localhost:8080/grafana')
    expect(grafanaDashboardUrl('logs-traces')).toBe('http://localhost:8080/grafana/d/logs-traces')
  })

  it('is empty when Grafana is not configured', async () => {
    const { grafanaDashboardUrl } = await load('')
    expect(grafanaDashboardUrl('incident-analysis', { trace_id: 'abc' })).toBe('')
  })
})
