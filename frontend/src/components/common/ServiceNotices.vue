<script setup lang="ts">
/**
 * 頁面上方的系統提示（放在頁首下面，每一頁都會看到）：
 *   - 後端暫時不在：「系統更新中，稍後會自動恢復」，恢復後自己消失
 *   - 有新前端版本：「有新版本，重新整理即可使用」＋重新整理按鈕，可以關閉，不強制
 */
import { useI18n } from 'vue-i18n'
import AppBanner from '@/components/common/AppBanner.vue'
import { Button } from '@/components/ui/button'
import {
  dismissNewVersion,
  hasNewVersion,
  newVersionDismissed,
  reloadPage,
} from '@/composables/useAppVersion'
import { useServiceStatus } from '@/composables/useServiceStatus'

const { t } = useI18n()
const { maintenance } = useServiceStatus()
</script>

<template>
  <div
    v-if="maintenance || (hasNewVersion && !newVersionDismissed)"
    class="flex flex-col gap-2 px-3 pt-3 sm:px-4"
  >
    <AppBanner v-if="maintenance" type="info">{{ t('common.maintenanceNotice') }}</AppBanner>
    <AppBanner v-if="hasNewVersion && !newVersionDismissed" type="info">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span>{{ t('common.newVersionNotice') }}</span>
        <span class="flex items-center gap-2">
          <Button size="sm" @click="reloadPage">{{ t('common.newVersionReload') }}</Button>
          <Button size="sm" variant="ghost" @click="dismissNewVersion">{{
            t('common.close')
          }}</Button>
        </span>
      </div>
    </AppBanner>
  </div>
</template>
