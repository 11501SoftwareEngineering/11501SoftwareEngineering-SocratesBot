<script setup lang="ts">
import type { DialogContentEmits, DialogContentProps } from 'reka-ui'

import type { HTMLAttributes } from 'vue'
import { XIcon } from '@lucide/vue'
import { reactiveOmit } from '@vueuse/core'
import { cn } from '@/lib/utils'
import { DialogClose, DialogContent, DialogPortal, useForwardPropsEmits } from 'reka-ui'
import { Button } from '@/components/ui/button'
import DialogOverlay from './DialogOverlay.vue'
import { useI18n } from 'vue-i18n'
import { popIn } from '@/composables/useTactile'

const { t } = useI18n()

defineOptions({
  inheritAttrs: false,
})

const props = withDefaults(
  defineProps<
    DialogContentProps & {
      class?: HTMLAttributes['class']
      showCloseButton?: boolean
      /** 彈性彈出（值得慶祝的時刻）；預設是溫和彈出 */
      bouncy?: boolean
    }
  >(),
  {
    showCloseButton: true,
    bouncy: false,
  },
)
const emits = defineEmits<DialogContentEmits>()

const delegatedProps = reactiveOmit(props, 'class', 'bouncy')

const forwarded = useForwardPropsEmits(delegatedProps, emits)

/**
 * 所有對話框打開時都會彈出（useTactile 的 popIn，減少動態時不動）。
 * 對話框內容一掛上 reka-ui 就會送出 open-auto-focus（焦點管理），event.target 就是對話框本體
 */
function onOpenAutoFocus(event: Event) {
  popIn(event.target as HTMLElement, props.bouncy)
}
</script>

<template>
  <DialogPortal>
    <DialogOverlay />
    <DialogContent
      data-slot="dialog-content"
      v-bind="{ ...$attrs, ...forwarded }"
      @open-auto-focus="onOpenAutoFocus"
      :class="
        cn(
          'bg-popover text-popover-foreground data-open:animate-in data-closed:animate-out data-closed:fade-out-0 data-open:fade-in-0 data-closed:zoom-out-95 data-open:zoom-in-95 ring-foreground/10 grid grid-cols-1 max-w-[calc(100%-2rem)] gap-6 rounded-2xl p-6 text-body ring-1 duration-100 sm:max-w-md fixed top-1/2 left-1/2 z-50 w-full -translate-x-1/2 -translate-y-1/2 outline-none',
          props.class,
        )
      "
    >
      <slot />

      <DialogClose v-if="showCloseButton" data-slot="dialog-close" as-child>
        <Button variant="ghost" class="absolute top-4 right-4" size="icon-sm">
          <XIcon />
          <span class="sr-only">{{ t('common.close') }}</span>
        </Button>
      </DialogClose>
    </DialogContent>
  </DialogPortal>
</template>
