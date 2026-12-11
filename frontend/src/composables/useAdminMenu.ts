import { computed, ref } from 'vue'
import { useMediaQuery } from '@vueuse/core'

/**
 * 管理員左側選單的開關，頁首的按鈕（AppHeader）和版型（AdminLayout）共用同一份狀態。
 *   寬螢幕（lg 以上）：選單預設展開，按按鈕收起／展開
 *   窄螢幕：選單預設收起，按按鈕從左邊滑出（drawerOpen），換頁就關
 *
 * 用法：
 *   const menu = useAdminMenu()
 *   <button :aria-expanded="menu.expanded.value" @click="menu.toggle()">
 */
const collapsed = ref(false)
const drawerOpen = ref(false)

export function useAdminMenu() {
  const isWide = useMediaQuery('(min-width: 1024px)')

  function toggle() {
    if (isWide.value) collapsed.value = !collapsed.value
    else drawerOpen.value = !drawerOpen.value
  }

  /** 選單現在看不看得到（給按鈕的 aria-expanded） */
  const expanded = computed(() => (isWide.value ? !collapsed.value : drawerOpen.value))

  return { isWide, collapsed, drawerOpen, expanded, toggle }
}
