/**
 * 「後端暫時不在」的狀態（部署重建後端時，約幾十秒）。
 * 這個檔案不能 import api/client.ts（client.ts 要 import 這裡，會變成互相引用）；
 * 輪詢健康檢查、恢復後重抓資料的部分在 composables/useServiceStatus.ts。
 */
import { readonly, ref } from 'vue'

const maintenanceState = ref(false)

/** 後端現在是不是暫時連不上（畫面上方要顯示「系統更新中」） */
export const maintenance = readonly(maintenanceState)

/**
 * 這個回應是不是「後端暫時不在」：
 *   - 502 且不是後端自己回的 JSON 錯誤：nginx 連不到後端（後端正在重啟）
 *   - 503 且內容是 {"detail": "maintenance"}：nginx 轉成的維修訊號
 * 其他 503（例如健康檢查回報資料庫異常）、500 都是真的錯誤，不算。
 * 後端自己回的 502 帶 detail（例如模型供應商失敗），後端是活著的，不算。
 */
export function isMaintenanceResponse(status: number | undefined, data: unknown): boolean {
  if (status === 502) return !hasApiDetail(data)
  if (status !== 503) return false
  return (data as { detail?: unknown } | null | undefined)?.detail === 'maintenance'
}

function hasApiDetail(data: unknown): boolean {
  return typeof data === 'object' && data !== null && 'detail' in data
}

/** 收到「後端暫時不在」的回應時呼叫；重複呼叫沒有影響 */
export function reportMaintenance() {
  maintenanceState.value = true
}

/** 後端恢復了 */
export function clearMaintenance() {
  maintenanceState.value = false
}
