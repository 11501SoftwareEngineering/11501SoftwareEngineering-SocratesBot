import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { AxiosError } from 'axios'
import IncidentAnalysisView from '../IncidentAnalysisView.vue'
import { adminConsoleApi, type IncidentAnalysis } from '@/api/adminConsole'

type Module = typeof import('@/api/adminConsole')
type Api = Module['adminConsoleApi']

vi.mock('@/api/adminConsole', async (importOriginal) => {
  const actual = await importOriginal<Module>()
  return {
    ...actual,
    adminConsoleApi: {
      startIncidentAnalysis: vi.fn<Api['startIncidentAnalysis']>(),
      getIncidentAnalysis: vi.fn<Api['getIncidentAnalysis']>(),
    },
  }
})
vi.mock('@/lib/grafana', () => ({
  grafanaDashboardUrl: (uid: string, variables: Record<string, string>) =>
    `/grafana/d/${uid}?var-trace_id=${variables.trace_id}`,
}))

const TRACE = 'dfb8fb2f6fedfc7fe976e7fc04c35483'
const queued: IncidentAnalysis = {
  id: 'a2934759-8fd6-4504-ad97-1907af232dbd',
  trace_id: TRACE,
  status: 'queued',
  created_at: '2026-12-12T09:31:26Z',
  finished_at: null,
  error: null,
  evidence: null,
  triage: null,
  analysis: null,
  script: null,
}
const done: IncidentAnalysis = {
  ...queued,
  status: 'done',
  finished_at: '2026-12-12T09:31:40Z',
  evidence: {
    trigger: { method: 'POST', route: '/api/v1/auth/register', status_code: 500, duration_ms: 116 },
  },
  triage: { mode: 'MODE_DATABASE_LOGIC', keywords: ['0x00'], primary_error: 'DBAPIError' },
  analysis: {
    category: '資料限制',
    root_cause: 'name 含有 NUL 字元，PostgreSQL 拒絕寫入。',
    location: { file: 'app/schemas/auth.py', function: 'RegisterRequest', line: 10 },
    fix: '拒絕含 NUL 的字串並回 422。',
    expected_signature: { status_code: 500, error_fragment: 'Internal Server Error' },
  },
  script: "print('HTTP 500 Internal Server Error')\n",
}

describe('IncidentAnalysisView', () => {
  let wrapper: VueWrapper | undefined
  let router: Router

  async function mountAt(path: string) {
    router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: '/admin/incidents', name: 'AdminIncidents', component: IncidentAnalysisView },
      ],
    })
    await router.push(path)
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    wrapper = mount(
      { template: '<RouterView />' },
      {
        global: { plugins: [router, [VueQueryPlugin, { queryClient: client }]] },
      },
    )
    await flushPromises()
    return wrapper
  }

  afterEach(() => {
    wrapper?.unmount()
    vi.clearAllMocks()
    vi.useRealTimers()
  })

  it('starts the trace from the Grafana link and keeps the analysis in the URL', async () => {
    vi.mocked(adminConsoleApi.startIncidentAnalysis).mockResolvedValue(queued)
    vi.mocked(adminConsoleApi.getIncidentAnalysis).mockResolvedValue(queued)
    const w = await mountAt(`/admin/incidents?trace_id=${TRACE.toUpperCase()}`)

    expect(w.get<HTMLInputElement>('[data-testid="incident-trace-id"]').element.value).toBe(
      TRACE.toUpperCase(),
    )
    await w.get('form').trigger('submit')
    await flushPromises()

    expect(adminConsoleApi.startIncidentAnalysis).toHaveBeenCalledWith(TRACE)
    expect(router.currentRoute.value.query).toMatchObject({ id: queued.id, trace_id: TRACE })
    expect(w.get('[data-testid="incident-status"]').text()).toBe('排隊中')
  })

  it('does not start a malformed trace id', async () => {
    const w = await mountAt('/admin/incidents')

    await w.get('[data-testid="incident-trace-id"]').setValue('not-a-trace')
    await w.get('form').trigger('submit')

    expect(w.text()).toContain('Trace ID 是 32 個十六進位字元')
    expect(w.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(adminConsoleApi.startIncidentAnalysis).not.toHaveBeenCalled()
  })

  it('polls until the analysis is done, then shows the result and the repro command', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.mocked(adminConsoleApi.getIncidentAnalysis)
      .mockResolvedValueOnce({ ...queued, status: 'analyzing' })
      .mockResolvedValue(done)
    const w = await mountAt(`/admin/incidents?id=${queued.id}`)
    expect(w.get('[data-testid="incident-status"]').text()).toBe('分析中')

    await vi.advanceTimersByTimeAsync(2000)
    await flushPromises()

    expect(w.get('[data-testid="incident-status"]').text()).toBe('完成')
    expect(w.text()).toContain('POST /api/v1/auth/register → 500')
    expect(w.get('[data-testid="incident-root-cause"]').text()).toBe(done.analysis!.root_cause)
    expect(w.text()).toContain('app/schemas/auth.py:10 RegisterRequest')
    expect(w.get('[data-testid="incident-command"]').text()).toBe(
      'make -C backend repro INCIDENT="<路徑>" BASE_URL=http://localhost:8000',
    )
    expect(w.text()).toContain('把指令中的 <路徑> 換成檔案的絕對路徑')
    expect(w.get('[data-testid="incident-grafana-report"]').attributes('href')).toBe(
      `/grafana/d/incident-analysis?var-trace_id=${TRACE}`,
    )
    await vi.advanceTimersByTimeAsync(6000)
    expect(adminConsoleApi.getIncidentAnalysis).toHaveBeenCalledTimes(2)
  })

  it('downloads the whole analysis as the incident JSON', async () => {
    vi.mocked(adminConsoleApi.getIncidentAnalysis).mockResolvedValue(done)
    const blobs: Blob[] = []
    URL.createObjectURL = vi.fn<(blob: Blob) => string>((blob) => {
      blobs.push(blob)
      return 'blob:incident'
    })
    URL.revokeObjectURL = vi.fn<(url: string) => void>()
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    const w = await mountAt(`/admin/incidents?id=${done.id}`)

    await w
      .findAll('button')
      .find((b) => b.text() === '下載事件 JSON')!
      .trigger('click')

    expect(JSON.parse(await blobs[0]!.text())).toEqual(done)
    const link = click.mock.contexts[0] as HTMLAnchorElement
    expect(link.download).toBe(`incident-${done.id}.json`)
    click.mockRestore()
  })

  it('shows why an analysis failed', async () => {
    vi.mocked(adminConsoleApi.getIncidentAnalysis).mockResolvedValue({
      ...queued,
      status: 'failed',
      finished_at: '2026-12-12T09:31:30Z',
      error: '收集證據失敗：Tempo 找不到這個 trace',
    })
    const w = await mountAt(`/admin/incidents?id=${queued.id}`)

    expect(w.get('[data-testid="incident-status"]').text()).toBe('失敗')
    expect(w.text()).toContain('收集證據失敗：Tempo 找不到這個 trace')
  })

  it('says when the backend no longer has the analysis', async () => {
    vi.mocked(adminConsoleApi.getIncidentAnalysis).mockRejectedValue(
      Object.assign(new AxiosError('Not Found'), {
        response: { status: 404, data: { detail: 'Analysis not found' } },
      }),
    )
    const w = await mountAt(`/admin/incidents?id=${queued.id}`)

    expect(w.get('[data-testid="incident-analysis"]').text()).toContain('找不到這個分析')
  })
})
