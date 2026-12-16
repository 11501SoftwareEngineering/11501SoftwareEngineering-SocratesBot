<script setup lang="ts" generic="K extends string">
/**
 * 底線分頁。對應 Figma 的「個人報告｜對話紀錄｜全班摘要」「摘要審閱｜學生報告 10」「學生名單 10｜助教管理｜黑名單」：
 * 底下一條 2px 深色線，目前分頁下面是一條 6px 粗線。
 *
 * - 每個分頁有 to → 用網址切換（RouterLink，aria-current="page"）
 * - 沒有 to → 用 v-model 切換（按鈕，aria-pressed）
 * - size="lg"：分頁平均分配寬度、目前分頁粗體（課程頁右側「成員管理」的「學生名單｜助教管理｜黑名單」，Figma 改成 22px；手機上縮小，三個分頁才放得下）
 * - 手機上照 Material Design「fixed tabs」：每個分頁一樣寬、文字置中；放不下（英文、西文的分頁名稱比較長）時文字先折成兩行；
 *   還是放不下才讓分頁列左右滑（捲軸藏起來），目前的分頁會自動捲進畫面。sm 以上維持一行。
 *   中文只在空白處換行（keep-all），「學生名單」才不會被拆成一字一行
 * - 有數字徽章的分頁比較高：每個分頁都撐滿同一個高度，文字和底線才會對齊
 * - 切換分頁時粗線會滑到新的分頁下面（帶一點彈性）；第一次顯示不滑。
 *   量不到分頁位置的時候（還沒排版、單元測試的 jsdom）改用每個分頁自己的 after: 粗線，一樣看得到
 * - 按下有縮放回彈手感（v-press）
 */
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { RouteLocationRaw } from 'vue-router'
import CountBadge from '@/components/common/CountBadge.vue'
import { vPress } from '@/composables/useTactile'

const props = withDefaults(
  defineProps<{
    items: { key: K; label: string; count?: number; to?: RouteLocationRaw }[]
    label: string
    size?: 'md' | 'lg'
  }>(),
  { size: 'md' },
)
const current = defineModel<K>()

const scrollEl = ref<HTMLElement | null>(null)
const listEl = ref<HTMLElement | null>(null)
/** 滑動粗線的位置（相對於可以左右滑的那一層）；null 表示量不到，改用分頁自己的 after: 粗線 */
const indicator = ref<{ left: number; width: number } | null>(null)
/** 第一次量完才開啟滑動動畫，避免一打開頁面粗線從左邊滑過來 */
const animated = ref(false)

/**
 * 用 offsetLeft／offsetWidth（排版位置），不用 getBoundingClientRect：
 * 切換分頁時被點的分頁正在 v-press 縮放，量畫面上的大小會偏小
 */
function measure() {
  const tabs = listEl.value?.querySelectorAll<HTMLElement>('[data-tab-key]') ?? []
  const el = [...tabs].find((tab) => tab.dataset.tabKey === current.value)
  indicator.value = el?.offsetWidth ? { left: el.offsetLeft, width: el.offsetWidth } : null
  revealCurrent(el)
}

/** 分頁列可以左右滑時，目前的分頁被捲到外面就把它捲進來（不用 scrollIntoView：它也會捲動整頁） */
function revealCurrent(el: HTMLElement | undefined) {
  const box = scrollEl.value
  if (!box || !el) return
  if (el.offsetLeft < box.scrollLeft) box.scrollLeft = el.offsetLeft
  else if (el.offsetLeft + el.offsetWidth > box.scrollLeft + box.clientWidth)
    box.scrollLeft = el.offsetLeft + el.offsetWidth - box.clientWidth
}

// 視窗寬度改變、字型載入完成都會讓分頁變寬變窄：看著整排和每一個分頁的大小
let observer: ResizeObserver | undefined
function observeTabs() {
  const list = listEl.value
  if (!list || typeof ResizeObserver === 'undefined') return
  observer ??= new ResizeObserver(measure)
  observer.disconnect()
  observer.observe(list)
  for (const li of list.children) observer.observe(li)
}

onMounted(() => {
  measure()
  observeTabs()
  requestAnimationFrame(() => (animated.value = true))
})
onBeforeUnmount(() => observer?.disconnect())
watch(current, () => void nextTick(measure))
watch(
  () => props.items,
  () =>
    void nextTick(() => {
      measure()
      observeTabs()
    }),
  { deep: true },
)
</script>

<template>

  <nav :aria-label="label" class="relative">
    <ul ref="listEl" class="flex border-b-2 border-foreground">
      <li v-for="item in items" :key="item.key" :class="['flex', size === 'lg' && 'flex-1']">
        <component
          :is="item.to ? 'RouterLink' : 'button'"
          v-bind="
            item.to ? { to: item.to } : { type: 'button', 'aria-pressed': item.key === current }
          "
          v-press
          :data-tab-key="item.key"
          class="relative flex h-full w-full items-center gap-2 rounded-t px-3 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          :class="[
            size === 'lg'
              ? 'justify-center px-0.5 pb-4 text-body-lg whitespace-nowrap sm:px-2 sm:text-header'
              : 'pb-4 text-header whitespace-nowrap',
            item.key === current
              ? 'text-foreground'
              : 'text-muted-foreground hover:text-foreground',
            item.key === current &&
              !indicator &&
              'after:absolute after:inset-x-0 after:-bottom-1 after:h-1.5 after:bg-foreground',
            size === 'lg' && (item.key === current ? 'font-bold' : 'font-normal'),
          ]"
          :aria-current="item.to && item.key === current ? 'page' : undefined"
          @click="item.to ? undefined : (current = item.key)"
        >
          <component
            :is="item.to ? 'RouterLink' : 'button'"
            v-bind="
              item.to ? { to: item.to } : { type: 'button', 'aria-pressed': item.key === current }
            "
            v-press
            :data-tab-key="item.key"
            class="relative flex h-full w-full items-center gap-2 rounded-t px-3 leading-tight [word-break:keep-all] outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 sm:whitespace-nowrap"
            :class="[
              size === 'lg'
                ? 'justify-center px-0.5 pb-4 text-center text-body-lg sm:px-2 sm:text-header'
                : 'justify-center pb-4 text-center text-header sm:justify-start sm:text-left',
              item.key === current
                ? 'text-foreground'
                : 'text-muted-foreground hover:text-foreground',
              item.key === current &&
                !indicator &&
                'after:absolute after:inset-x-0 after:-bottom-1 after:h-1.5 after:bg-foreground',
              size === 'lg' && (item.key === current ? 'font-bold' : 'font-normal'),
            ]"
            :aria-current="item.to && item.key === current ? 'page' : undefined"
            @click="item.to ? undefined : (current = item.key)"
          >
            {{ item.label }}
            <CountBadge v-if="item.count !== undefined" :count="item.count" />
          </component>
        </li>
      </ul>
      <!-- 位置跟分頁自己的 after: 粗線一樣：分頁底下 -4px、高 6px（比底線多出 2px，這一層底部留了 4px） -->
      <span
        v-if="indicator"
        aria-hidden="true"
        data-tab-indicator
        class="pointer-events-none absolute bottom-0.5 h-1.5 bg-foreground"
        :class="
          animated &&
          'transition-[left,width] duration-300 ease-[cubic-bezier(0.34,1.56,0.64,1)] motion-reduce:transition-none'
        "
        :style="{ left: `${indicator.left}px`, width: `${indicator.width}px` }"
      />
    </div>
  </nav>
</template>
