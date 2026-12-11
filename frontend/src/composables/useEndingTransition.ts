/**
 * 播放對話結束轉場（components/student/EndingTransition.vue）。
 *
 *   playEndingTransition(() => router.replace(reportLink))
 *
 * 轉場會跨過換頁（對話頁被拆掉後還要在報告頁上退場），所以不放在對話頁裡，
 * 而是另外建一個小 Vue app 掛在 body 上，播完自己移除。
 */
import { createApp } from 'vue'
import EndingTransition from '@/components/student/EndingTransition.vue'

export function playEndingTransition(onCovered: () => void) {
  const host = document.createElement('div')
  host.dataset.endingTransition = ''
  document.body.appendChild(host)
  const app = createApp(EndingTransition, {
    onCovered,
    onDone: () => {
      app.unmount()
      host.remove()
    },
  })
  app.mount(host)
}
