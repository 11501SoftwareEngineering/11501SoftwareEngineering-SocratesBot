import { computed, ref, watch } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/** 「沉浸模式」開關記在瀏覽器的 key */
export const IMMERSIVE_KEY = 'ui:immersive'
/**
 * 沉浸模式是橫的舞台畫面：螢幕要橫放（寬比高大）而且至少 640px 寬才提供。
 * 電腦、平板橫放、手機轉橫向都可以；直向的手機和平板不行。
 */
export const IMMERSIVE_MEDIA = '(orientation: landscape) and (min-width: 640px)'

function readStored(): boolean {
  try {
    return localStorage.getItem(IMMERSIVE_KEY) === '1'
  } catch {
    return false
  }
}

/**
 * 對話頁的「沉浸模式」開關：預設關閉，開關狀態記在 localStorage。
 *   enabled   使用者的選擇（開關的狀態）
 *   available 螢幕是橫的才提供；直向時開關變灰，提示轉成橫向
 *   active    真的要用沉浸模式畫面：選了而且螢幕是橫的。開著時轉成直向會回到一般聊天畫面，轉回橫向又回來
 */
export function useImmersiveMode() {
  const enabled = ref(readStored())
  watch(enabled, (value) => {
    try {
      localStorage.setItem(IMMERSIVE_KEY, value ? '1' : '0')
    } catch {
      // 瀏覽器不讓存就算了：只是下次進來不會記得
    }
  })
  const available = useMediaQuery(IMMERSIVE_MEDIA)
  const active = computed(() => enabled.value && available.value)
  return { enabled, available, active }
}
