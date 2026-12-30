<script setup lang="ts">
/**
 * 甜甜圈圖：全班觀點分布。對應 Figma P13-1、P08_Student_Result_03 左邊的圓環，中間是總人數。
 * 用 SVG 畫，每一段的顏色跟下面的群組卡片圓點一樣（groupColor）。
 * selectable 時每一段可以用滑鼠點選（再點一次取消），選了之後其他段變淡；
 * 圖對螢幕報讀器是隱藏的，用的地方要另外放鍵盤也能操作的選項（SummaryOverview 的觀點標籤）。
 * 顯示時圓環從 12 點鐘方向順時針畫出來、中間總數從 0 數上去（約 0.8 秒；減少動態時直接是完成的樣子）。
 */
import { computed, onBeforeUnmount, onBeforeUpdate, onMounted, ref } from 'vue'
import { groupColor } from './colors'
import { tween, vCountUp } from '@/composables/useTactile'

const props = defineProps<{
  counts: number[]
  total: number
  label: string
  selectable?: boolean
}>()
/** 選到第幾段；null 是全部 */
const selected = defineModel<number | null>('selected', { default: null })
function toggle(index: number) {
  if (props.selectable) selected.value = selected.value === index ? null : index
}

const R = 40
const C = 2 * Math.PI * R
const segments = computed(() => {
  const sum = props.counts.reduce((a, b) => a + b, 0) || 1
  let offset = 0
  return props.counts.map((count, i) => {
    const length = (count / sum) * C
    const segment = {
      color: groupColor(i),
      dash: `${length} ${C - length}`,
      offset: -offset,
      start: offset,
      length,
    }
    offset += length
    return segment
  })
})

/**
 * 畫出來的動畫：直接改每一段 circle 的 stroke-dasharray（不經過 Vue），
 * 掃到的角度 = 進度 × 圓周，每一段只畫出已經掃到的部分。結束時剛好是 Vue 綁定的值。
 */
const svgEl = ref<SVGSVGElement | null>(null)
let stopSweep: (() => void) | undefined

function finishSweep() {
  stopSweep?.()
  stopSweep = undefined
  svgEl.value?.querySelectorAll('[data-segment]').forEach((circle, i) => {
    const s = segments.value[i]
    if (s) circle.setAttribute('stroke-dasharray', s.dash)
  })
}

onMounted(() => {
  const circles = svgEl.value?.querySelectorAll('[data-segment]')
  if (!circles?.length) return
  stopSweep = tween(0.8, (p) => {
    const swept = p * C
    circles.forEach((circle, i) => {
      const s = segments.value[i]
      if (!s) return
      const visible = Math.min(Math.max(swept - s.start, 0), s.length)
      circle.setAttribute('stroke-dasharray', `${visible} ${C - visible}`)
    })
    if (p >= 1) stopSweep = undefined
  })
})
// 資料更新、離開頁面前先停下來並還原，Vue 才會照新的值畫
onBeforeUpdate(finishSweep)
onBeforeUnmount(finishSweep)
</script>

<template>
  <figure class="relative size-[135px] shrink-0" :aria-label="label">
    <svg ref="svgEl" viewBox="0 0 100 100" class="size-full -rotate-90" aria-hidden="true">
      <circle cx="50" cy="50" :r="R" fill="none" class="stroke-border" stroke-width="13" />
      <circle
        v-for="(s, i) in segments"
        :key="i"
        data-segment
        cx="50"
        cy="50"
        :r="R"
        fill="none"
        :stroke="s.color"
        stroke-width="13"
        :stroke-dasharray="s.dash"
        :stroke-dashoffset="s.offset"
        class="transition-opacity motion-reduce:transition-none"
        :class="[
          selectable && 'cursor-pointer hover:opacity-80',
          selected !== null && selected !== i && 'opacity-30',
        ]"
        @click="toggle(i)"
      />
    </svg>
    <figcaption
      v-count-up
      class="pointer-events-none absolute inset-0 flex items-center justify-center text-h1-title text-foreground"
    >
      {{ total }}
    </figcaption>
  </figure>
</template>
