<script setup lang="ts">
/**
 * 管理員：帳號管理。分成「學生｜老師｜管理員」三個分頁，分頁上的數字是各自符合搜尋的人數。
 *   學生、老師：表格每列一個帳號，點帳號看詳情；可以改名、重設密碼；老師分頁可以新增老師，老師可以刪除
 *   管理員（設定檔的超級管理員）：只列出來，不能點、沒有操作
 * 分頁、搜尋、頁碼放在網址（?role=&q=&page=），按上一頁會保留。
 * API：GET /admin/users、PATCH /admin/users/{id}、POST /admin/users/{id}/reset-password、
 *      POST /admin/teachers、DELETE /admin/teachers/{id}
 */
import { computed, ref, watch } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { refDebounced } from '@vueuse/core'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  ADMIN_ACCOUNT_TABS,
  ADMIN_PAGE_SIZE,
  adminConsoleApi,
  adminConsoleKeys,
  type AdminAccountTab,
  type AdminUser,
} from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import AdminPagination from '@/components/admin/AdminPagination.vue'
import CreateTeacherDialog from '@/components/admin/CreateTeacherDialog.vue'
import DeleteTeacherDialog from '@/components/admin/DeleteTeacherDialog.vue'
import RenameUserDialog from '@/components/admin/RenameUserDialog.vue'
import ResetPasswordDialogs from '@/components/admin/ResetPasswordDialogs.vue'
import QueryState from '@/components/common/QueryState.vue'
import SearchInput from '@/components/common/SearchInput.vue'
import TabNav from '@/components/common/TabNav.vue'
import { AddRingIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { formatDate } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()

function setQuery(patch: Record<string, string | undefined>) {
  void router.replace({ query: { ...route.query, ...patch } })
}

const role = computed<AdminAccountTab>({
  get: () => {
    const value = route.query.role
    return ADMIN_ACCOUNT_TABS.includes(value as AdminAccountTab)
      ? (value as AdminAccountTab)
      : 'USER'
  },
  set: (value) => setQuery({ role: value === 'USER' ? undefined : value, page: undefined }),
})
const page = computed<number>({
  get: () => Math.max(1, Number(route.query.page) || 1),
  set: (value) => setQuery({ page: value > 1 ? String(value) : undefined }),
})

const keyword = ref(typeof route.query.q === 'string' ? route.query.q : '')
const debouncedKeyword = refDebounced(keyword, 300)
watch(debouncedKeyword, (q) => setQuery({ q: q.trim() || undefined, page: undefined }))

const params = computed(() => ({
  role: role.value,
  q: typeof route.query.q === 'string' ? route.query.q : undefined,
  page: page.value,
  page_size: ADMIN_PAGE_SIZE,
}))

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => adminConsoleKeys.users(params.value)),
  queryFn: () => adminConsoleApi.getUsers(params.value),
  placeholderData: keepPreviousData,
})
const items = computed(() => data.value?.items ?? [])

const TAB_LABELS: Record<AdminAccountTab, string> = {
  USER: 'roles.STUDENT',
  TEACHER: 'roles.TEACHER',
  ADMIN: 'roles.SUPER_ADMIN',
}
const tabs = computed(() =>
  ADMIN_ACCOUNT_TABS.map((key) => ({
    key,
    label: t(TAB_LABELS[key]),
    count: data.value?.counts[key],
  })),
)

const isAdminTab = computed(() => role.value === 'ADMIN')

const createOpen = ref(false)
const renameTarget = ref<AdminUser | null>(null)
const resetTarget = ref<AdminUser | null>(null)
const deleteTarget = ref<AdminUser | null>(null)

/** 表格裡的按鈕：只有文字，字級跟表格一樣 */
const rowButtonClass = 'px-3 py-1 text-body'
</script>

<template>
  <div class="flex flex-col gap-6">
    <AdminPageTitle :title="t('adminConsole.users.title')" />
    <TabNav v-model="role" :items="tabs" :label="t('adminConsole.users.tabsLabel')" />

    <section :class="[cardClass, 'flex flex-col gap-4 p-[30px]']">
      <div class="flex flex-col items-stretch gap-3 sm:flex-row sm:items-center">
        <SearchInput v-model="keyword" :label="t('adminConsole.users.search')" class="sm:flex-1" />
        <Button v-if="role === 'TEACHER'" class="self-end sm:self-auto" @click="createOpen = true">
          <AddRingIcon /> {{ t('admin.addTeacher') }}
        </Button>
      </div>

      <QueryState
        :loading="isPending"
        :error="error"
        :empty="items.length === 0"
        :empty-text="keyword ? t('adminConsole.users.notFound') : t('adminConsole.users.empty')"
        :error-text="t('adminConsole.users.loadError')"
        @retry="refetch()"
      >
        <div class="-mx-3 overflow-x-auto">
          <!-- 三個分頁的欄位和寬度都一樣（table-fixed＋colgroup），切換分頁時表格不會跳動；
               管理員沒有的欄位顯示「—」 -->
          <table :class="[tableClass.table, 'min-w-[860px] table-fixed']">
            <colgroup>
              <col class="w-[15%]" />
              <col class="w-[15%]" />
              <col class="w-[10%]" />
              <col class="w-[14%]" />
              <col class="w-[14%]" />
              <col />
            </colgroup>
            <thead :class="tableClass.head">
              <tr>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.account') }}</th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.name') }}</th>
                <th scope="col" :class="tableClass.th">
                  {{ t('adminConsole.columns.courseCount') }}
                </th>
                <th scope="col" :class="tableClass.th">
                  {{ t('adminConsole.columns.createdAt') }}
                </th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.status') }}</th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.actions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="user in items" :key="user.id" :class="tableClass.row">
                <!-- 管理員只列出來：不能點、沒有操作 -->
                <th scope="row" :class="[tableClass.td, 'truncate font-normal']">
                  <span v-if="isAdminTab">{{ user.account_id }}</span>
                  <RouterLink
                    v-else
                    :to="{ name: 'AdminUser', params: { userId: user.id } }"
                    :class="tableLinkClass"
                  >
                    {{ user.account_id }}
                  </RouterLink>
                </th>
                <td :class="[tableClass.td, 'truncate']">{{ user.name }}</td>
                <td :class="tableClass.td">{{ isAdminTab ? '—' : user.course_count }}</td>
                <td :class="[tableClass.td, 'whitespace-nowrap']">
                  {{ formatDate(user.created_at) }}
                </td>
                <!-- 剛建立或剛重設密碼、還沒登入改密碼的帳號是「待修改密碼」（換字色），其他都是「正常」 -->
                <td
                  :class="[tableClass.td, user.must_change_password && 'text-destructive-dark']"
                >
                  {{
                    user.must_change_password
                      ? t('adminConsole.users.mustChange')
                      : t('adminConsole.users.statusNormal')
                  }}
                </td>
                <td :class="tableClass.td">
                  <span v-if="isAdminTab" class="text-muted-foreground">—</span>
                  <div v-else class="flex gap-2">
                    <Button
                      variant="secondary"
                      :class="rowButtonClass"
                      :aria-label="t('adminConsole.users.renameAria', { name: user.name })"
                      @click="renameTarget = user"
                    >
                      {{ t('adminConsole.users.rename') }}
                    </Button>
                    <Button
                      variant="secondary"
                      :class="rowButtonClass"
                      :aria-label="t('admin.resetAria', { name: user.name })"
                      @click="resetTarget = user"
                    >
                      {{ t('admin.password.reset') }}
                    </Button>
                    <Button
                      v-if="user.role === 'TEACHER'"
                      variant="destructive"
                      :class="rowButtonClass"
                      :aria-label="t('admin.deleteAria', { name: user.name })"
                      @click="deleteTarget = user"
                    >
                      {{ t('common.delete') }}
                    </Button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </QueryState>

      <AdminPagination
        v-if="data"
        v-model:page="page"
        :total="data.total"
        :page-size="data.page_size"
      />
    </section>

    <CreateTeacherDialog v-model:open="createOpen" />
    <RenameUserDialog v-model:target="renameTarget" />
    <ResetPasswordDialogs v-model:target="resetTarget" />
    <DeleteTeacherDialog v-model:target="deleteTarget" />
  </div>
</template>
