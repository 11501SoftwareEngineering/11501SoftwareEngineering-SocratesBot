<script setup lang="ts">
/**
 * 沉浸模式右上角的選單：平常只有一顆淡淡的 ☰，不跟導魷搶注意力。
 *   - 滑鼠移上去：按鈕往左展開，跟 ☰ 同一排、中間沒有空隙，直接平移過去就能按
 *   - 移開 0.4 秒後收起（手抖一下滑出去不會馬上不見）
 *   - 點 ☰：固定展開，再點一次、點別的地方或按 Esc 收起。觸控和鍵盤用這個方式
 *
 * 用法：<StoryMenu><Button>紀錄</Button>…</StoryMenu>
 */
import { onBeforeUnmount, ref, useId, useTemplateRef, computed } from 'vue'
import { useEventListener } from '@vueuse/core'
import { useI18n } from 'vue-i18n'
import { MenuIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'

const { t } = useI18n()

/** 滑鼠移開後多久收起 */
const CLOSE_DELAY_MS = 400

const root = useTemplateRef<HTMLElement>('root')
const id = `story-menu-${useId()}`
const hovered = ref(false)
const pinned = ref(false)
const open = computed(() => hovered.value || pinned.value)
let timer: ReturnType<typeof setTimeout> | undefined

function stopTimer() {
  clearTimeout(timer)
  timer = undefined
}
// 觸控也會送 pointerenter，接著才是 click；不擋掉的話點一下會先展開又馬上當成第二下
function onEnter(event: PointerEvent) {
  if (event.pointerType !== 'mouse') return
  stopTimer()
  hovered.value = true
}
function onLeave(event: PointerEvent) {
  if (event.pointerType !== 'mouse' || !hovered.value || timer) return
  timer = setTimeout(() => {
    timer = undefined
    hovered.value = false
  }, CLOSE_DELAY_MS)
}
// 按「縮小」時整個舞台搬到別的地方，瀏覽器不會送 pointerleave：滑鼠在外面移動也算離開
useEventListener(document, 'pointermove', (event: PointerEvent) => {
  if (hovered.value && !root.value?.contains(event.target as Node)) onLeave(event)
})
function close() {
  stopTimer()
  hovered.value = false
  pinned.value = false
}
function onClick() {
  if (pinned.value) close()
  else pinned.value = true
}
useEventListener(document, 'pointerdown', (event: PointerEvent) => {
  if (!root.value?.contains(event.target as Node)) close()
})
function onEsc() {
  if (!open.value) return
  close()
  root.value?.querySelector<HTMLElement>('[aria-expanded]')?.focus()
}
onBeforeUnmount(stopTimer)
</script>

<template>
  <div
    ref="root"
    class="story-menu"
    :class="{ open }"
    @pointerenter="onEnter"
    @pointerleave="onLeave"
    @keydown.esc.stop="onEsc"
  >
    <Button
      size="icon-sm"
      variant="secondary"
      class="story-menu-toggle bg-card/80 backdrop-blur-sm"
      :aria-label="t('story.menu')"
      :aria-expanded="open"
      :aria-controls="id"
      @click="onClick"
    >
      <MenuIcon />
    </Button>
    <Transition name="story-menu">
      <div v-show="open" :id="id" class="story-menu-items"><slot /></div>
    </Transition>
  </div>
</template>

<style scoped>
/* ☰ 在 DOM 裡排第一（鍵盤先到它），畫面上在最右邊 */
.story-menu {
  display: flex;
  flex-direction: row-reverse;
  align-items: flex-start;
  /* 感應範圍比按鈕大一圈，不用瞄得很準 */
  padding: 12px;
}
.story-menu-toggle {
  opacity: 0.5;
  transition: opacity 0.2s;
}
.story-menu.open .story-menu-toggle,
.story-menu-toggle:focus-visible {
  opacity: 1;
}
/* 間距用 padding 不用 gap／margin：滑鼠從 ☰ 移到按鈕的路上都算在選單裡 */
.story-menu-items {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  max-width: calc(100cqw - 80px);
  padding-right: 8px;
}
.story-menu-enter-active,
.story-menu-leave-active {
  transition:
    opacity 0.18s,
    transform 0.18s ease-out;
}
.story-menu-enter-from,
.story-menu-leave-to {
  opacity: 0;
  transform: translateX(16px);
}
@media (prefers-reduced-motion: reduce) {
  .story-menu-enter-active,
  .story-menu-leave-active {
    transition: none;
  }
}
</style>
