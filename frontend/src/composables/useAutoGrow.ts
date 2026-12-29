import { nextTick, onMounted, watch, type Ref } from 'vue'
import { useResizeObserver } from '@vueuse/core'

/**
 * 多行輸入框跟著內容長高，最高由 CSS 的 max-height 限制。
 * - 還沒到最高就不出現捲軸（高度有小數時，瀏覽器會差不到 1px 就冒出捲軸）
 * - 藏起來時（v-show）量到的高度是 0：重新顯示、或寬度改變時再算一次
 * - 到最高之後才能捲動；語音輸入中（followEnd）自動捲到最下面，看得到剛講的字
 */
export function useAutoGrow(
  textarea: Readonly<Ref<HTMLTextAreaElement | null | undefined>>,
  text: Ref<string>,
  followEnd: () => boolean,
) {
  function resize() {
    const el = textarea.value
    if (!el) return
    const top = el.scrollTop
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
    el.style.overflowY = el.scrollHeight > el.clientHeight + 1 ? 'auto' : 'hidden'
    el.scrollTop = followEnd() ? el.scrollHeight : top
  }
  // 送出後清空、語音輸入填入文字、輸入框重新出現時都要調整
  watch([text, textarea], () => void nextTick(resize))
  onMounted(resize)
  // 只看寬度：高度是這裡自己改的
  let width = 0
  useResizeObserver(textarea, ([entry]) => {
    const next = entry?.contentRect.width ?? 0
    if (next === width) return
    width = next
    if (next) resize()
  })
}
