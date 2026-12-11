<script setup lang="ts">
import { provide } from 'vue'
import { FORM_FIELD_LAYOUT } from './FormField.vue'
// Figma「P03_Register」「P04_Login」：欄位標籤 32px 粗體、輸入框高 63px、提示 22px（和對話框一樣）
provide(FORM_FIELD_LAYOUT, 'dialog')
// 登入、註冊頁中間的白色卡片（Figma Login / Register）。
</script>

<template>
  <!--
    手機上照一般註冊／登入表單的做法縮小（web.dev、Material：標籤在欄位上方約 16px、欄位 44–56px 高、
    圖片小到整張表單一個畫面放得下）：標籤 16px、欄位 48px、說明文字 14px、卡片內距縮小。sm 以上照 Figma。
  -->
  <div class="flex justify-center px-4 py-4 sm:py-16">
    <div
      class="w-full max-w-[626px] rounded-2xl border border-border bg-card px-4 py-5 shadow-elevated max-sm:[&_input]:h-12 max-sm:[&_label]:text-body-lg max-sm:[&_label]:font-bold max-sm:[&_p.text-right]:text-caption sm:px-[68px] sm:py-[27px]"
    >
      <slot />
    </div>
  </div>
</template>
