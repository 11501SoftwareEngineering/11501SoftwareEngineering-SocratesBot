<script setup lang="ts">
/**
 * 「沉浸模式」開關（對話頁標題右邊）。role="switch"，鍵盤按空白鍵或 Enter 切換。
 * 螢幕是直的時候（unavailable）開關變灰不能按，旁邊提示「轉成橫向就能使用」。
 * onDark：放在沉浸模式舞台上（深色背景）的樣子，半透明深色底、白字。
 *
 * 用法：<ImmersiveToggle v-model="immersive" :unavailable="!immersiveAvailable" />
 */
import { useId } from 'vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const model = defineModel<boolean>({ default: false })
const props = withDefaults(defineProps<{ unavailable?: boolean; onDark?: boolean }>(), {
  unavailable: false,
  onDark: false,
})
const hintId = `immersive-hint-${useId()}`

function toggle() {
  if (!props.unavailable) model.value = !model.value
}
</script>

<template>
  <span class="inline-flex items-center gap-2">
    <button
      type="button"
      role="switch"
      :aria-checked="model && !unavailable"
      :aria-disabled="unavailable || undefined"
      :aria-describedby="unavailable ? hintId : undefined"
      class="inline-flex h-8 items-center gap-2 rounded-full text-body outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
      :class="[
        unavailable && 'cursor-not-allowed opacity-50',
        onDark ? 'bg-black/40 px-3 text-white backdrop-blur-sm' : 'px-1 text-foreground',
      ]"
      @click="toggle"
    >
      <span>{{ t('story.immersive') }}</span>
      <span
        class="relative h-5 w-9 shrink-0 rounded-full transition-colors"
        :class="model && !unavailable ? 'bg-primary' : 'bg-secondary'"
        aria-hidden="true"
      >
        <span
          class="absolute top-0.5 left-0.5 size-4 rounded-full bg-card shadow-sm transition-transform motion-reduce:transition-none"
          :class="model && !unavailable && 'translate-x-4'"
        />
      </span>
    </button>
    <span v-if="unavailable" :id="hintId" class="text-caption text-muted-foreground">{{
      t('story.rotateHint')
    }}</span>
  </span>
</template>
