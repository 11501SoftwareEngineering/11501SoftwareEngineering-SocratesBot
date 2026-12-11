/**
 * 前端新版本提示。
 * build 時 vite.config.ts 會把版本（git commit 短碼）寫進 dist/version.json，
 * 同一個值也編進程式裡（__APP_VERSION__）。這裡定時抓 version.json 比對，
 * 不一樣就提示「有新版本，重新整理即可使用」，不強制重新整理。
 *
 * 開發模式（含 dev:mock）的版本是 'dev'，不檢查，所以不會一直跳提示。
 */
import { onScopeDispose, readonly, ref } from 'vue'

export const VERSION_CHECK_INTERVAL = 5 * 60_000
/** 換頁觸發的檢查，最少間隔一分鐘 */
export const VERSION_CHECK_THROTTLE = 60_000
/** 資源載入失敗後自動重新整理，10 秒內不會再自動重來 */
export const PRELOAD_RELOAD_WINDOW = 10_000
export const PRELOAD_RELOAD_KEY = 'preload-reloaded-at'

const newVersionState = ref(false)
const dismissedState = ref(false)

export const hasNewVersion = readonly(newVersionState)
export const newVersionDismissed = readonly(dismissedState)

let lastCheckedAt = 0

/**
 * 抓 version.json 比對。
 * @param force 定時檢查用 true；換頁用 false（一分鐘內抓過就略過）
 * @param current 目前執行中的版本（測試時可帶入）
 */
export async function checkVersion(force = false, current = __APP_VERSION__) {
  if (current === 'dev' || newVersionState.value) return
  const now = Date.now()
  if (!force && now - lastCheckedAt < VERSION_CHECK_THROTTLE) return
  lastCheckedAt = now
  try {
    const response = await fetch(`${import.meta.env.BASE_URL}version.json`, { cache: 'no-store' })
    if (!response.ok) return
    const data = (await response.json()) as { version?: unknown }
    if (typeof data.version === 'string' && data.version && data.version !== current) {
      newVersionState.value = true
    }
  } catch {
    // 離線、被 nginx 擋掉或不是 JSON 都當作沒有新版本，下次再檢查
  }
}

export function dismissNewVersion() {
  dismissedState.value = true
}

export function reloadPage() {
  location.reload()
}

/**
 * 懶載入的 chunk 載入失敗（通常是部署了新版，舊檔案已經不在）：
 * 自動重新整理一次；10 秒內已經重新整理過，就改成顯示新版本提示，避免無限重新整理。
 */
export function handlePreloadError(event: Event) {
  event.preventDefault()
  let last = 0
  try {
    last = Number(sessionStorage.getItem(PRELOAD_RELOAD_KEY) ?? 0)
  } catch {
    // 讀不到當作沒重新整理過
  }
  if (Date.now() - last < PRELOAD_RELOAD_WINDOW) {
    newVersionState.value = true
    dismissedState.value = false
    return
  }
  try {
    sessionStorage.setItem(PRELOAD_RELOAD_KEY, String(Date.now()))
  } catch {
    // 記不住就不自動重新整理，免得停不下來
    newVersionState.value = true
    return
  }
  reloadPage()
}

/** 在 main.ts 呼叫：Vite 在懶載入失敗時會發出 vite:preloadError */
export function listenPreloadError() {
  window.addEventListener('vite:preloadError', handlePreloadError)
}

/** 在 App.vue 呼叫一次：每 5 分鐘檢查一次；換頁時由 App.vue 呼叫 checkVersion() */
export function useAppVersion() {
  const timer = setInterval(() => void checkVersion(true), VERSION_CHECK_INTERVAL)
  onScopeDispose(() => clearInterval(timer))
}
