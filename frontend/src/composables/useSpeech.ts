import { ref } from 'vue'
import { i18n, localeInfo } from '@/i18n'

/** 目前正在朗讀哪一則（同一時間只會唸一則），所有 useSpeech 共用 */
const speakingId = ref<string | null>(null)

/**
 * 朗讀文字：用瀏覽器內建的語音（Web Speech API），不需要後端。
 * 對應 Figma 對話紀錄裡 AI 訊息下方的喇叭圖示。
 *
 * 用法：
 *   const { supported, isSpeaking, toggle } = useSpeech()
 *   toggle('m1', '要唸的文字')
 *
 * 瀏覽器不支援（supported = false）時，畫面上就不顯示喇叭按鈕。
 */
export function useSpeech() {
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window

  function stop() {
    if (!supported) return
    window.speechSynthesis.cancel()
    speakingId.value = null
  }

  function speak(id: string, text: string) {
    if (!supported) return
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.lang = localeInfo(i18n.global.locale.value).speech
    utterance.onend = utterance.onerror = () => {
      if (speakingId.value === id) speakingId.value = null
    }
    speakingId.value = id
    window.speechSynthesis.speak(utterance)
  }

  /** iOS Safari 的第一次朗讀一定要在點擊當下觸發，否則沒聲音也沒有 onend；點擊時先唸空字串解鎖 */
  function unlock() {
    if (supported) window.speechSynthesis.speak(new SpeechSynthesisUtterance(''))
  }

  function toggle(id: string, text: string) {
    if (speakingId.value === id) stop()
    else speak(id, text)
  }

  const isSpeaking = (id: string) => speakingId.value === id

  return { supported, isSpeaking, speak, toggle, stop, unlock }
}
