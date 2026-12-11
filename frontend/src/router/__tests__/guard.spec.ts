import { describe, expect, it } from 'vitest'
import router from '@/router'

/**
 * 全域守衛（beforeEach）只會因為 requiresAuth、guestOnly、teaching、roles 這幾個 meta 擋人或導走。
 * 公告頁（Home）一個都沒有，所以登入的人打開 / 或 /announcements 不會被導回自己的首頁。
 * 這裡只解析路由、不真的載入頁面元件，避免測試被動態載入拖慢。
 */
describe('router：公告頁是公開頁', () => {
  it.each(['/', '/announcements'])('%s 對應 Home，沒有任何擋人或導走的 meta', (path) => {
    const resolved = router.resolve(path)
    expect(resolved.name).toBe('Home')
    expect(resolved.meta.requiresAuth).toBeFalsy()
    expect(resolved.meta.guestOnly).toBeFalsy()
    expect(resolved.meta.teaching).toBeFalsy()
    expect(resolved.meta.roles).toBeUndefined()
  })
})
