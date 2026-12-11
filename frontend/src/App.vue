<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, watch } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AppFooter from '@/components/common/AppFooter.vue'
import AppHeader from '@/components/common/AppHeader.vue'
import ChangePasswordDialog from '@/components/common/ChangePasswordDialog.vue'
import ServiceNotices from '@/components/common/ServiceNotices.vue'
import { checkVersion, useAppVersion } from '@/composables/useAppVersion'
import { usePasswordDialog } from '@/composables/usePasswordDialog'
import { useLocaleSync } from '@/composables/useUiLanguage'
import { updateDocumentTitle } from '@/router'
import { useAuthStore } from '@/stores/auth'
import { useI18n } from 'vue-i18n'

const { t, locale } = useI18n()

// Demo 模式（VITE_USE_MOCK=true）才載入 Debug 面板，正式版不會打包進來
const DebugPanel =
  import.meta.env.VITE_USE_MOCK === 'true'
    ? defineAsyncComponent(() => import('@/mocks/DebugPanel.vue'))
    : null

const authStore = useAuthStore()
const passwordDialog = usePasswordDialog()
const route = useRoute()

// 介面語言：載入語言檔、更新 <html lang>；換語言時分頁標題也跟著換
useLocaleSync()
watch(locale, () => updateDocumentTitle(route))

// 新版本檢查：每 5 分鐘一次，換頁時也檢查（一分鐘內最多一次）
useAppVersion()
watch(
  () => route.fullPath,
  () => void checkVersion(),
)

// 老師第一次登入要先改密碼：強制打開、不能關
const passwordOpen = computed({
  get: () => authStore.mustChangePassword || passwordDialog.isOpen.value,
  set: (value: boolean) => (passwordDialog.isOpen.value = value),
})

// 重新整理後，用保存的 token 跟後端確認身分（GET /users/me）
onMounted(() => {
  if (authStore.isAuthenticated) void authStore.fetchCurrentUser()
})
</script>

<template>
  <div class="flex min-h-dvh flex-col bg-background text-foreground">
    <a
      href="#main"
      class="sr-only z-50 rounded-lg bg-card px-4 py-2 focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >{{ t('common.skipToContent') }}</a
    >
    <AppHeader />
    <ServiceNotices />
    <main id="main" class="flex flex-1 flex-col">
      <RouterView />
    </main>
    <AppFooter />
    <ChangePasswordDialog
      v-if="authStore.isAuthenticated"
      v-model:open="passwordOpen"
      :forced="authStore.mustChangePassword"
    />
    <component :is="DebugPanel" v-if="DebugPanel" />
  </div>
</template>
