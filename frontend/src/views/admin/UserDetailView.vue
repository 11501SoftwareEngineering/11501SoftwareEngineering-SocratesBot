<script setup lang="ts">
/**
 * 管理員：學生／老師的帳號詳情（基本資料＋教授、加入過的課程的表格），可以改名、重設密碼；老師可以刪除。
 * API：GET /admin/users/{id}、PATCH /admin/users/{id}、POST /admin/users/{id}/reset-password、
 *      DELETE /admin/teachers/{id}
 */
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { adminConsoleApi, adminConsoleKeys, type AdminUserCourse } from '@/api/adminConsole'
import DeleteTeacherDialog from '@/components/admin/DeleteTeacherDialog.vue'
import RenameUserDialog from '@/components/admin/RenameUserDialog.vue'
import ResetPasswordDialogs from '@/components/admin/ResetPasswordDialogs.vue'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import CountBadge from '@/components/common/CountBadge.vue'
import QueryState from '@/components/common/QueryState.vue'
import StatusTag from '@/components/common/StatusTag.vue'
import { Button } from '@/components/ui/button'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { formatDate } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const userId = computed(() => String(route.params.userId))

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => adminConsoleKeys.user(userId.value)),
  queryFn: () => adminConsoleApi.getUser(userId.value),
})

/** 麵包屑回到這個帳號所在的分頁 */
const listRoute = computed(() => ({
  name: 'AdminUsers',
  query: data.value?.role === 'TEACHER' ? { role: 'TEACHER' } : {},
}))
const breadcrumbs = computed(() => [{ label: t('routes.adminUsers'), to: listRoute.value }])

const roleLabel = computed(() =>
  data.value?.role === 'TEACHER' ? t('roles.TEACHER') : t('roles.STUDENT'),
)

function courseRoleLabel(course: AdminUserCourse) {
  if (course.course_role === 'TEACHER') return t('adminConsole.user.teaching')
  if (course.course_role === 'TA') return t('roles.TA')
  return t('roles.STUDENT')
}

type Target = { id: string; account_id: string; name: string }
const renameTarget = ref<Target | null>(null)
const resetTarget = ref<Target | null>(null)
const deleteTarget = ref<Target | null>(null)
</script>

<template>
  <div>
    <QueryState
      :loading="isPending"
      :error="error"
      :error-text="t('adminConsole.user.loadError')"
      @retry="refetch()"
    >
      <template v-if="data">
        <AdminPageTitle :breadcrumbs="breadcrumbs" :title="data.name">
          <template #after-title>
            <StatusTag v-if="data.is_super_admin" tone="accent">
              {{ t('adminConsole.users.superAdmin') }}
            </StatusTag>
            <StatusTag v-else-if="data.must_change_password" tone="secondary">
              {{ t('adminConsole.users.mustChange') }}
            </StatusTag>
          </template>
        </AdminPageTitle>

        <div class="mt-4 flex flex-wrap items-center justify-between gap-4">
          <ul class="flex flex-col text-body-lg text-muted-foreground sm:flex-row sm:gap-x-6">
            <li>{{ t('admin.account', { account: data.account_id }) }}</li>
            <li>{{ t('adminConsole.user.role', { role: roleLabel }) }}</li>
            <li>{{ t('admin.createdAt', { date: formatDate(data.created_at) }) }}</li>
          </ul>
          <div v-if="!data.is_super_admin" class="flex flex-wrap gap-3">
            <Button variant="secondary" @click="renameTarget = data">
              {{ t('adminConsole.users.rename') }}
            </Button>
            <Button variant="secondary" @click="resetTarget = data">
              {{ t('admin.password.reset') }}
            </Button>
            <Button
              v-if="data.role === 'TEACHER'"
              variant="destructive"
              @click="deleteTarget = data"
            >
              {{ t('common.delete') }}
            </Button>
          </div>
        </div>

        <section
          :class="[cardClass, 'mt-6 flex flex-col gap-4 p-[30px]']"
          aria-labelledby="user-courses-title"
        >
          <div class="flex items-center gap-2">
            <h2 id="user-courses-title" class="text-h2-title text-foreground">
              {{ t('adminConsole.user.courses') }}
            </h2>
            <CountBadge :count="data.courses.length" />
          </div>
          <p v-if="data.courses.length === 0" class="text-body-lg text-muted-foreground">
            {{ t('adminConsole.user.noCourses') }}
          </p>
          <div v-else class="-mx-3 overflow-x-auto">
            <table :class="[tableClass.table, 'min-w-[560px]']">
              <thead :class="tableClass.head">
                <tr>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.course') }}</th>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.role') }}</th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.joinedAt') }}
                  </th>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.leftAt') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="course in data.courses"
                  :key="`${course.course_id}-${course.course_role}`"
                  :class="tableClass.row"
                >
                  <th scope="row" :class="[tableClass.td, 'font-normal']">
                    <RouterLink
                      :to="{ name: 'AdminCourse', params: { courseId: course.course_id } }"
                      :class="tableLinkClass"
                    >
                      {{ course.course_name }}
                    </RouterLink>
                  </th>
                  <td :class="tableClass.td">{{ courseRoleLabel(course) }}</td>
                  <td :class="[tableClass.td, 'whitespace-nowrap']">
                    {{ formatDate(course.joined_at) || '—' }}
                  </td>
                  <td :class="[tableClass.td, 'whitespace-nowrap']">
                    {{ formatDate(course.left_at) || '—' }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </QueryState>

    <RenameUserDialog v-model:target="renameTarget" />
    <ResetPasswordDialogs v-model:target="resetTarget" />
    <DeleteTeacherDialog v-model:target="deleteTarget" @deleted="router.replace(listRoute)" />
  </div>
</template>
