import { computed, ref, watch, type Ref } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/** 「沉浸模式」記在瀏覽器的 key */
export const IMMERSIVE_KEY = 'ui:immersive'
/** 沉浸模式的大小：全螢幕（1）或頁面內（0） */
export const IMMERSIVE_FULL_KEY = 'ui:immersive-full'
/** 沉浸模式右邊的對話紀錄有沒有打開 */
export const IMMERSIVE_LOG_KEY = 'ui:immersive-log'
/**
 * 沉浸模式是橫的舞台畫面：螢幕要橫放（寬比高大）而且至少 640px 寬才提供。
 * 電腦、平板橫放、手機轉橫向都可以；直向的手機和平板不行。
 */
export const IMMERSIVE_MEDIA = '(orientation: landscape) and (min-width: 640px)'

/** 記在 localStorage 的開或關；瀏覽器不讓存就只有這次有效 */
function storedFlag(key: string, fallback: boolean): Ref<boolean> {
  let initial = fallback
  try {
    const stored = localStorage.getItem(key)
    if (stored !== null) initial = stored === '1'
  } catch {
    // 讀不到就用預設值
  }
  const flag = ref(initial)
  watch(flag, (value) => {
    try {
      localStorage.setItem(key, value ? '1' : '0')
    } catch {
      // 瀏覽器不讓存就算了：只是下次進來不會記得
    }
  })
  return flag
}

/**
 * 對話頁的「沉浸模式」：預設關閉，選擇記在 localStorage。
 *   enabled    使用者的選擇
 *   available  螢幕是橫的才提供；直向時按鈕變灰，提示轉成橫向
 *   active     真的要用沉浸模式畫面：選了而且螢幕是橫的。開著時轉成直向會回到一般聊天畫面，轉回橫向又回來
 *   fullscreen 鋪滿整個畫面（預設），或是放在頁面裡
 *   logOpen    右邊的對話紀錄打開了沒（預設收起）
 */
export function useImmersiveMode() {
  const enabled = storedFlag(IMMERSIVE_KEY, false)
  const fullscreen = storedFlag(IMMERSIVE_FULL_KEY, true)
  const logOpen = storedFlag(IMMERSIVE_LOG_KEY, false)
  const available = useMediaQuery(IMMERSIVE_MEDIA)
  const active = computed(() => enabled.value && available.value)
  return { enabled, available, active, fullscreen, logOpen }
}
