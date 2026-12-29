import { computed, ref, type Ref } from 'vue'
import { useEventListener } from '@vueuse/core'

interface Drag {
  pointerId: number
  ids: string[]
  from: number
  startY: number
  dy: number
  rects: { top: number; bottom: number }[]
}

/**
 * 垂直清單的拖曳排序。拖曳中只用 transform 移動畫面，放開才回報新順序：
 * 拖到一半搬動 DOM 會讓觸控中斷。
 * 滑鼠可以按住整列；觸控只能按把手（data-drag-handle），按其他地方仍可捲動頁面。
 */
export function useDragOrder(options: {
  ids: Ref<string[]>
  disabled: Ref<boolean>
  onReorder: (ids: string[]) => void
}) {
  const drag = ref<Drag>()

  // 其他列被越過中線就讓位：在上面的往下移、在下面的往上移
  const shifts = computed(() => {
    const d = drag.value
    const own = d?.rects[d.from]
    if (!d || !own) return []
    return d.rects.map((rect, i) => {
      const middle = (rect.top + rect.bottom) / 2
      if (i < d.from && own.top + d.dy < middle) return 1
      if (i > d.from && own.bottom + d.dy > middle) return -1
      return 0
    })
  })

  function start(event: PointerEvent, index: number) {
    if (drag.value || options.disabled.value || options.ids.value.length < 2) return
    if (event.button !== 0) return
    const target = event.target as Element
    const onHandle = !!target.closest('[data-drag-handle]')
    if (!onHandle && (event.pointerType !== 'mouse' || target.closest('button, a, input'))) return
    const list = (event.currentTarget as Element).parentElement
    if (!list) return
    drag.value = {
      pointerId: event.pointerId,
      ids: [...options.ids.value],
      from: index,
      startY: event.pageY,
      dy: 0,
      rects: Array.from(list.children, (row) => {
        const { top, bottom } = row.getBoundingClientRect()
        return { top, bottom }
      }),
    }
  }

  const cancel = () => (drag.value = undefined)

  useEventListener(window, 'pointermove', (event: PointerEvent) => {
    const d = drag.value
    const own = d?.rects[d.from]
    const first = d?.rects[0]
    const last = d?.rects[d.rects.length - 1]
    if (!d || !own || !first || !last || event.pointerId !== d.pointerId) return
    // 不能拖出清單
    d.dy = Math.min(Math.max(event.pageY - d.startY, first.top - own.top), last.bottom - own.bottom)
  })
  useEventListener(window, 'pointerup', (event: PointerEvent) => {
    const d = drag.value
    if (!d || event.pointerId !== d.pointerId) return
    const to = d.from - shifts.value.reduce<number>((sum, shift) => sum + shift, 0)
    cancel()
    // 拖曳途中清單變了（例如重新讀取到別的分頁的修改），舊位置已經沒有意義
    if (d.ids.join() === options.ids.value.join()) move(d.from, to)
  })
  useEventListener(window, 'pointercancel', (event: PointerEvent) => {
    if (event.pointerId === drag.value?.pointerId) cancel()
  })
  useEventListener(window, 'keydown', (event: KeyboardEvent) => {
    if (event.key === 'Escape') cancel()
  })

  /** 把第 from 個移到第 to 個；超出範圍、沒有變動或停用時不做事，回傳有沒有移動 */
  function move(from: number, to: number) {
    const ids = [...options.ids.value]
    if (options.disabled.value || from === to || to < 0 || to >= ids.length) return false
    const [id] = ids.splice(from, 1)
    if (!id) return false
    ids.splice(to, 0, id)
    options.onReorder(ids)
    return true
  }

  function rowStyle(index: number) {
    const d = drag.value
    const own = d?.rects[d.from]
    if (!d || !own) return undefined
    if (index === d.from) return { transform: `translateY(${d.dy}px)` }
    const [a, b] = d.rects
    const step = own.bottom - own.top + (a && b ? b.top - a.bottom : 0)
    return { transform: `translateY(${(shifts.value[index] ?? 0) * step}px)` }
  }

  return { dragging: computed(() => drag.value?.from), start, move, rowStyle }
}
