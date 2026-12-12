import { ref, watch } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { isOpeningTranslationError } from '@/api/sessions'
import axios from 'axios'

/** Report fallback follows #341: explicit original mode, reset for a new reader language/session. */
export function useReportTranslationFallback(sessionId: () => string) {
  const auth = useAuthStore()
  const showOriginal = ref(false)
  watch([sessionId, () => auth.user?.preferred_language], () => (showOriginal.value = false), {
    flush: 'sync',
  })
  const translationError = (error: unknown) =>
    !showOriginal.value &&
    (isOpeningTranslationError(error) ||
      (axios.isAxiosError(error) && error.response?.status === 413))
  return { showOriginal, translationError }
}
