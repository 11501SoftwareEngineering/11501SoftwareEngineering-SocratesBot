/**
 * 後端暫時不在時的自動恢復：
 * 顯示提示的期間，每 15 秒用 GET /api/v1/health 確認後端回來了沒；
 * 回來之後提示消失，並把畫面上的查詢重抓一次，使用者不用重新整理。
 *
 * 健康檢查用單純的 axios，不走 apiClient：不帶登入 token，也不會觸發 401 續期或登出的流程。
 * 輪詢只會有一個（模組層級），App 卸載時停止。
 */
import axios from 'axios'
import { onScopeDispose, watch } from 'vue'
import { clearMaintenance, maintenance } from '@/api/serviceStatus'
import { API_BASE_URL } from '@/api/client'
import { queryClient } from '@/queryClient'

export const HEALTH_POLL_INTERVAL = 15_000

let timer: ReturnType<typeof setInterval> | null = null
let checking = false

/** 後端健康（HTTP 200）才算恢復；後端回報資料庫或 Redis 異常時是 503，仍然不算 */
async function isBackendHealthy() {
  try {
    const response = await axios.get(`${API_BASE_URL}/health`, {
      timeout: 5000,
      validateStatus: () => true,
    })
    return response.status === 200
  } catch {
    return false
  }
}

/** 檢查一次；恢復了就清除提示、停止輪詢、重抓畫面上的資料 */
export async function checkBackendRecovered() {
  if (checking) return
  checking = true
  try {
    if (!(await isBackendHealthy())) return
    stopPolling()
    clearMaintenance()
    await queryClient.refetchQueries({ type: 'active' })
  } finally {
    checking = false
  }
}

export function startPolling() {
  if (timer) return
  timer = setInterval(() => void checkBackendRecovered(), HEALTH_POLL_INTERVAL)
}

export function stopPolling() {
  if (timer) clearInterval(timer)
  timer = null
}

/** 在 App.vue 呼叫一次：提示出現時開始輪詢，消失或 App 卸載時停止 */
export function useServiceStatus() {
  watch(maintenance, (on) => (on ? startPolling() : stopPolling()), { immediate: true })
  onScopeDispose(stopPolling)
  return { maintenance }
}
