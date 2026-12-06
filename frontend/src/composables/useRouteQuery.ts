import { computed } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { parsePage } from '@/lib/utils'

/**
 * 把篩選條件放在網址（?from=&to=&page=…），重新整理、上一頁都會保留。
 *
 * router.replace 是非同步的：網址還沒更新前又改了另一個值（例如「清除日期」同時清掉
 * from 和 to），直接拿 route.query 當底會把前一次的修改蓋掉。所以每次都以「最後一次
 * 要求的網址」為底，等導覽完成才改回讀 route.query。
 *
 * 用法：
 *   const query = useRouteQuery()
 *   const from = query.text('from', { resetPage: true })
 *   const page = query.page()
 */
export function useRouteQuery() {
  const route = useRoute()
  const router = useRouter()
  let requested: LocationQueryRaw | null = null

  function patch(values: Record<string, string | undefined>) {
    const next: LocationQueryRaw = { ...(requested ?? route.query), ...values }
    requested = next
    void router.replace({ query: next }).finally(() => {
      if (requested === next) requested = null
    })
  }

  /** 字串參數；空字串代表沒有這個參數。resetPage：改了就回第 1 頁 */
  function text(key: string, options: { resetPage?: boolean } = {}) {
    return computed<string>({
      get: () => {
        const value = route.query[key]
        return typeof value === 'string' ? value : ''
      },
      set: (value) =>
        patch({ [key]: value || undefined, ...(options.resetPage ? { page: undefined } : {}) }),
    })
  }

  /** 只接受 allowed 裡的值，其他（含沒有參數）都當成 fallback；fallback 不寫進網址 */
  function oneOf<T extends string>(
    key: string,
    allowed: readonly T[],
    fallback: T,
    options: { resetPage?: boolean } = {},
  ) {
    return computed<T>({
      get: () => {
        const value = route.query[key]
        return allowed.includes(value as T) ? (value as T) : fallback
      },
      set: (value) =>
        patch({
          [key]: value === fallback ? undefined : value,
          ...(options.resetPage ? { page: undefined } : {}),
        }),
    })
  }

  /** 頁碼，從 1 開始；第 1 頁不寫進網址 */
  function page() {
    return computed<number>({
      get: () => parsePage(route.query.page),
      set: (value) => patch({ page: value > 1 ? String(value) : undefined }),
    })
  }

  return { patch, text, oneOf, page }
}
