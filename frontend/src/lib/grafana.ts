/**
 * Grafana 監控（nginx 的 /grafana/）。
 * 網址由建置時的 VITE_GRAFANA_URL 決定：正式環境 /grafana/，dev 是 http://localhost:8080/grafana/；
 * 沒設定（例如 mock 模式）就不顯示連結。
 */
export const grafanaUrl = import.meta.env.VITE_GRAFANA_URL ?? ''

/** Empty when VITE_GRAFANA_URL is unset. */
export function grafanaDashboardUrl(uid: string, variables: Record<string, string> = {}): string {
  if (!grafanaUrl) return ''
  const search = new URLSearchParams(
    Object.entries(variables).map(([name, value]) => [`var-${name}`, value]),
  ).toString()
  return `${grafanaUrl.replace(/\/?$/, '/')}d/${uid}${search ? `?${search}` : ''}`
}
