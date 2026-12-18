<script setup lang="ts">
/**
 * 進入／離開沉浸模式的按鈕（對話頁標題右邊），跟旁邊的「查詢」「提早結束」同一種 Button。
 * 還沒開是「沉浸模式」，開著是「離開沉浸」。
 * 螢幕是直的時候（unavailable）按鈕變灰不能按，旁邊提示「轉成橫向就能使用」。
 *
 * 用法：<ImmersiveButton v-model="immersive" :unavailable="!immersiveAvailable" />
 */
import { useId } from 'vue'
import { useI18n } from 'vue-i18n'
import { Button } from '@/components/ui/button'

const { t } = useI18n()
const model = defineModel<boolean>({ default: false })
const props = withDefaults(defineProps<{ unavailable?: boolean }>(), { unavailable: false })
const hintId = `immersive-hint-${useId()}`

function toggle() {
  if (!props.unavailable) model.value = !model.value
}
</script>

<template>
  <span class="inline-flex items-center gap-2">
    <!-- 用 aria-disabled 而不是 disabled：鍵盤還是停得到，螢幕報讀器才唸得到原因 -->
    <Button
      size="sm"
      variant="secondary"
      :aria-disabled="unavailable || undefined"
      :aria-describedby="unavailable ? hintId : undefined"
      :class="unavailable && 'cursor-not-allowed opacity-50'"
      @click="toggle"
      >{{ model && !unavailable ? t('story.exitImmersive') : t('story.immersive') }}</Button
    >
    <span v-if="unavailable" :id="hintId" class="text-caption text-muted-foreground">{{
      t('story.rotateHint')
    }}</span>
  </span>
</template>
