<script setup lang="ts">
/**
 * 管理員篩選列的日期範圍：「開始日期 – 結束日期」＋清除。
 * 值是 YYYY-MM-DD（後端以台北時間解讀，兩端當天都包含）；空字串代表不限。
 * 結束日期不能早於開始日期：日曆用 min／max 擋住；用鍵盤輸入或網址帶進來的顛倒範圍，
 * 把另一端改成同一天（改哪一端就以哪一端為準，網址進來的以開始日期為準）。
 *
 * 用法：<DateRangeFilter v-model:from="from" v-model:to="to" />
 */
import { useId, watch } from 'vue'
import { CloseRingIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const from = defineModel<string>('from', { required: true })
const to = defineModel<string>('to', { required: true })
const fromId = useId()
const toId = useId()

// 手機上兩個日期欄位平分寬度（日期欄位原本的最小寬度會撐出畫面），高 44px 好點；sm 以上照原本
const inputClass =
  'h-11 min-w-0 flex-1 sm:h-10 sm:flex-none rounded-lg border border-border bg-background px-3 text-body text-foreground shadow-input outline-none hover:border-muted-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50'

watch(
  [from, to],
  ([start, end], previous) => {
    if (!start || !end || start <= end) return
    const onlyEndChanged = previous !== undefined && previous[0] === start
    if (onlyEndChanged) from.value = end
    else to.value = start
  },
  { immediate: true },
)

function clear() {
  from.value = ''
  to.value = ''
}
</script>

<template>
  <div
    class="flex w-full items-center gap-2 sm:w-auto"
    role="group"
    :aria-label="t('adminConsole.ai.dateRange')"
  >
    <label :for="fromId" class="sr-only">{{ t('adminConsole.ai.dateFrom') }}</label>
    <input
      :id="fromId"
      v-model="from"
      type="date"
      :max="to || undefined"
      :class="inputClass"
      data-testid="date-from"
    />
    <span aria-hidden="true" class="text-muted-foreground">–</span>
    <label :for="toId" class="sr-only">{{ t('adminConsole.ai.dateTo') }}</label>
    <input
      :id="toId"
      v-model="to"
      type="date"
      :min="from || undefined"
      :class="inputClass"
      data-testid="date-to"
    />
    <Button
      v-if="from || to"
      variant="ghost"
      size="icon-sm"
      :aria-label="t('adminConsole.ai.clearDates')"
      @click="clear"
    >
      <CloseRingIcon />
    </Button>
  </div>
</template>
