import { computed, ref, watch } from 'vue'
import { refDebounced } from '@vueuse/core'
import { useRoute, useRouter } from 'vue-router'

/**
 * 列表頁的搜尋框，關鍵字放在網址的 ?q=：打字停 300ms 才寫進網址（並回第 1 頁）。
 * 網址從外面改變（上一頁、點側邊欄）時，搜尋框也跟著改。
 *
 *   const { keyword, q } = useRouteKeyword()
 *   <SearchInput v-model="keyword" />，查詢用 q（網址上的值）
 */
export function useRouteKeyword() {
  const route = useRoute()
  const router = useRouter()
  const q = computed(() => (typeof route.query.q === 'string' ? route.query.q : ''))
  const keyword = ref(q.value)

  watch(refDebounced(keyword, 300), (value) => {
    const next = value.trim()
    // 跟網址一樣（例如剛從網址同步過來）就不動，免得把頁碼清掉
    if (next === q.value) return
    void router.replace({ query: { ...route.query, q: next || undefined, page: undefined } })
  })
  watch(q, (value) => {
    if (value !== keyword.value.trim()) keyword.value = value
  })

  return { keyword, q }
}
