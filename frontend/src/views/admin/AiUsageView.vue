<script setup lang="ts">
/**
 * 管理員：AI 用量與事件。兩個分頁（放在網址 ?tab=，預設是老師使用狀況）：
 *   老師使用狀況：每位老師一列，可篩日期、可依任一欄排序 → AiTeacherUsageTab
 *   事件列表：每次 AI 呼叫一列，可篩日期、老師、狀態、階段，統計跟著篩選變 → AiEventsTab
 * 兩個分頁共用網址上的日期範圍（?from=&to=），切換分頁時日期會保留。
 */
import { computed } from 'vue'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import AiEventsTab from '@/components/admin/AiEventsTab.vue'
import AiTeacherUsageTab from '@/components/admin/AiTeacherUsageTab.vue'
import TabNav from '@/components/common/TabNav.vue'
import { useRouteQuery } from '@/composables/useRouteQuery'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const query = useRouteQuery()

const TABS = ['teachers', 'events'] as const
const tab = query.oneOf('tab', TABS, 'teachers', { resetPage: true })
const tabs = computed(() => TABS.map((key) => ({ key, label: t(`adminConsole.ai.tabs.${key}`) })))
</script>

<template>
  <div class="flex flex-col gap-6">
    <AdminPageTitle :title="t('adminConsole.ai.title')" />
    <TabNav v-model="tab" :items="tabs" :label="t('adminConsole.ai.tabsLabel')" />
    <AiTeacherUsageTab v-if="tab === 'teachers'" />
    <AiEventsTab v-else />
  </div>
</template>
