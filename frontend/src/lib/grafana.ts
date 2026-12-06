/**
 * Grafana 監控（nginx 的 /grafana/）。
 * 網址由建置時的 VITE_GRAFANA_URL 決定：正式環境 /grafana/，dev 是 http://localhost:8080/grafana/；
 * 沒設定（例如 mock 模式）就不顯示連結。
 */
export const grafanaUrl = import.meta.env.VITE_GRAFANA_URL ?? ''
