/**
 * Grafana 監控（nginx 的 /grafana/，跟系統共用登入，只有 super admin 進得去）。
 * 網址由建置時的 VITE_GRAFANA_URL 決定：正式環境 /grafana/，dev 是 http://localhost:8080/grafana/；
 * 沒設定（例如 mock 模式）就不顯示連結。
 *
 * 用法：
 *   if (grafanaUrl) <a :href="grafanaUrl">
 *   isGrafanaRedirect('/grafana/') → true：登入頁看到這種 redirect 要整頁跳轉，不是 SPA 路由
 */
export const grafanaUrl = import.meta.env.VITE_GRAFANA_URL ?? ''

/** nginx 在沒登入時會把人導到 /login?redirect=/grafana/ */
export function isGrafanaRedirect(path: string): boolean {
  return !!grafanaUrl && path.startsWith('/grafana/')
}
