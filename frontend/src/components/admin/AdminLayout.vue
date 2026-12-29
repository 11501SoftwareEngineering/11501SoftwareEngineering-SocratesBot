<script setup lang="ts">
/**
 * 管理員頁面的共用版型：左側選單（帳號管理｜課程管理｜AI 用量與事件｜AI 事件分析｜監控儀表板）＋右側內容。
 *   監控儀表板是 Grafana（另開分頁），只在有設定 VITE_GRAFANA_URL 時顯示
 *   寬螢幕（lg 以上）：選單貼齊畫面左邊，內容填滿剩下的寬度；可以收起來
 *   窄螢幕：選單收起來，點了從左邊滑出；換頁、按 Esc、點旁邊就關
 * 開關按鈕在頁首「問導魷」右邊（AppHeader），狀態放在 useAdminMenu 共用。
 * 內容的寬度和外距統一由這裡決定，各管理頁面本身不再設定，切換頁面時版面不會跳動。
 */
import { computed, watch } from 'vue'
import {
  DialogClose,
  DialogContent,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from 'reka-ui'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { CloseRingIcon, ExternalIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { useAdminMenu } from '@/composables/useAdminMenu'
import { grafanaUrl } from '@/lib/grafana'
import { cn } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()

/** routes：哪些頁面算在這個選單項目底下（列表和它的詳情頁） */
const items = computed(() => [
  {
    key: 'users',
    label: t('routes.adminUsers'),
    to: 'AdminUsers',
    routes: ['AdminUsers', 'AdminUser'],
  },
  {
    key: 'courses',
    label: t('routes.adminCourses'),
    to: 'AdminCourses',
    routes: ['AdminCourses', 'AdminCourse'],
  },
  { key: 'ai', label: t('routes.adminAi'), to: 'AdminAi', routes: ['AdminAi'] },
  {
    key: 'incidents',
    label: t('routes.adminIncidents'),
    to: 'AdminIncidents',
    routes: ['AdminIncidents'],
  },
])

const activeKey = computed(
  () => items.value.find((item) => item.routes.includes(String(route.name)))?.key,
)

const linkClass = (active: boolean) =>
  cn(
    'block rounded-lg px-4 py-2.5 whitespace-nowrap text-header text-muted-foreground outline-none transition-colors hover:bg-background hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50',
    active && 'bg-secondary font-bold text-foreground hover:bg-secondary',
  )

/** 窄螢幕的滑出選單：換頁或視窗變寬時自動關掉 */
const { collapsed, drawerOpen, isWide } = useAdminMenu()
watch(
  () => route.fullPath,
  () => (drawerOpen.value = false),
)
watch(isWide, (wide) => {
  if (wide) drawerOpen.value = false
})
</script>

<template>
  <div class="flex flex-1">
    <aside
      :class="
        cn('hidden w-[220px] shrink-0 border-r border-border bg-card', !collapsed && 'lg:block')
      "
    >
      <nav :aria-label="t('adminConsole.nav')" class="sticky top-0 p-4">
        <ul class="flex flex-col gap-2">
          <li v-for="item in items" :key="item.key">
            <RouterLink
              :to="{ name: item.to }"
              :aria-current="activeKey === item.key ? 'page' : undefined"
              :class="linkClass(activeKey === item.key)"
            >
              {{ item.label }}
            </RouterLink>
          </li>
          <li v-if="grafanaUrl">
            <a
              :href="grafanaUrl"
              target="_blank"
              rel="noopener"
              :class="cn(linkClass(false), 'flex items-center gap-2')"
              data-testid="admin-grafana-link"
            >
              {{ t('routes.adminGrafana') }}
              <ExternalIcon aria-hidden="true" class="size-4" />
              <span class="sr-only">{{ t('adminConsole.opensInNewTab') }}</span>
            </a>
          </li>
        </ul>
      </nav>
    </aside>

    <div class="min-w-0 flex-1 px-4 pt-[30px] pb-12 lg:px-8">
      <RouterView />
    </div>

    <DialogRoot v-model:open="drawerOpen">
      <DialogPortal>
        <DialogOverlay class="fixed inset-0 z-50 bg-black/30 lg:hidden" />
        <DialogContent
          :aria-describedby="undefined"
          class="fixed inset-y-0 left-0 z-50 flex w-[260px] max-w-[85vw] flex-col gap-2 bg-card p-4 pt-[max(1rem,env(safe-area-inset-top))] shadow-elevated outline-none lg:hidden"
        >
          <div class="flex items-center justify-end">
            <!-- 標題只給螢幕報讀器，畫面上不顯示 -->
            <DialogTitle class="sr-only">
              {{ t('adminConsole.nav') }}
            </DialogTitle>
            <DialogClose as-child>
              <Button variant="ghost" size="icon-sm" :aria-label="t('adminConsole.closeMenu')">
                <CloseRingIcon aria-hidden="true" />
              </Button>
            </DialogClose>
          </div>
          <nav :aria-label="t('adminConsole.nav')">
            <ul class="flex flex-col gap-2">
              <li v-for="item in items" :key="item.key">
                <RouterLink
                  :to="{ name: item.to }"
                  :aria-current="activeKey === item.key ? 'page' : undefined"
                  :class="linkClass(activeKey === item.key)"
                >
                  {{ item.label }}
                </RouterLink>
              </li>
              <li v-if="grafanaUrl">
                <a
                  :href="grafanaUrl"
                  target="_blank"
                  rel="noopener"
                  :class="cn(linkClass(false), 'flex items-center gap-2')"
                  @click="drawerOpen = false"
                >
                  {{ t('routes.adminGrafana') }}
                  <ExternalIcon aria-hidden="true" class="size-4" />
                  <span class="sr-only">{{ t('adminConsole.opensInNewTab') }}</span>
                </a>
              </li>
            </ul>
          </nav>
        </DialogContent>
      </DialogPortal>
    </DialogRoot>
  </div>
</template>
