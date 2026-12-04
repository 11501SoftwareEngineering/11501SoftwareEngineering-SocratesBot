<script setup lang="ts">
/**
 * 管理員：課程詳情：授課老師，以及探究活動（含對話數）、課程成員兩個表格。
 *   成員只列出目前在課程中的學生和助教；可以把他們退出（退出後就不再列出），也可以刪除課程（回到課程列表）
 * API：GET／DELETE /admin/courses/{id}、DELETE /admin/courses/{id}/members/{userId}
 */
import { computed, ref } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { adminConsoleApi, adminConsoleKeys, type AdminCourseDetail } from '@/api/adminConsole'
import AdminConfirmDialog from '@/components/admin/AdminConfirmDialog.vue'
import DeleteCourseDialog from '@/components/admin/DeleteCourseDialog.vue'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import CountBadge from '@/components/common/CountBadge.vue'
import QueryState from '@/components/common/QueryState.vue'
import { Button } from '@/components/ui/button'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { formatDate } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const courseId = computed(() => String(route.params.courseId))

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => adminConsoleKeys.course(courseId.value)),
  queryFn: () => adminConsoleApi.getCourse(courseId.value),
})

const breadcrumbs = computed(() => [
  { label: t('routes.adminCourses'), to: { name: 'AdminCourses' } },
])

const STAGES = ['setup', 'conversation', 'summary'] as const
function stageLabel(stage: string) {
  return (STAGES as readonly string[]).includes(stage) ? t(`adminConsole.stages.${stage}`) : stage
}

function memberRoleLabel(role: string) {
  return role === 'TA' ? t('roles.TA') : t('roles.STUDENT')
}

type Member = AdminCourseDetail['members'][number]
const deleteTarget = ref<{ id: string; name: string } | null>(null)
const removeTarget = ref<Member | null>(null)
const removeDescription = (member: Member) =>
  member.role === 'TA'
    ? t('adminConsole.course.removeTaDescription', { name: member.user.name })
    : t('adminConsole.course.removeStudentDescription', { name: member.user.name })
</script>

<template>
  <div>
    <QueryState
      :loading="isPending"
      :error="error"
      :error-text="t('adminConsole.course.loadError')"
      @retry="refetch()"
    >
      <template v-if="data">
        <AdminPageTitle
          :breadcrumbs="breadcrumbs"
          :title="data.name"
          :description="data.description"
        />

        <div class="mt-4 flex flex-wrap items-center justify-between gap-4">
          <ul class="flex flex-col text-body-lg text-muted-foreground sm:flex-row sm:gap-x-6">
            <li>{{ t('adminConsole.course.inviteCode', { code: data.invitation_code }) }}</li>
            <li>
              {{
                t('adminConsole.course.instructors', {
                  names: data.instructors.map((p) => `${p.name}（${p.account_id}）`).join('、'),
                })
              }}
            </li>
            <li>{{ t('admin.createdAt', { date: formatDate(data.created_at) }) }}</li>
          </ul>
          <Button variant="destructive" @click="deleteTarget = data">
            {{ t('adminConsole.course.delete') }}
          </Button>
        </div>

        <section
          :class="[cardClass, 'mt-6 flex flex-col gap-4 p-[30px]']"
          aria-labelledby="course-topics-title"
        >
          <div class="flex items-center gap-2">
            <h2 id="course-topics-title" class="text-h2-title text-foreground">
              {{ t('adminConsole.course.topics') }}
            </h2>
            <CountBadge :count="data.topics.length" />
          </div>
          <p v-if="data.topics.length === 0" class="text-body-lg text-muted-foreground">
            {{ t('adminConsole.course.noTopics') }}
          </p>
          <div v-else class="-mx-3 overflow-x-auto">
            <table :class="[tableClass.table, 'min-w-[560px]']">
              <thead :class="tableClass.head">
                <tr>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.topic') }}</th>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.stage') }}</th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.sessions') }}
                  </th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.createdAt') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="topic in data.topics" :key="topic.id" :class="tableClass.row">
                  <th scope="row" :class="[tableClass.td, 'font-normal']">{{ topic.title }}</th>
                  <td :class="tableClass.td">{{ stageLabel(topic.stage) }}</td>
                  <td :class="tableClass.td">{{ topic.session_count }}</td>
                  <td :class="[tableClass.td, 'whitespace-nowrap']">
                    {{ formatDate(topic.created_at) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section
          :class="[cardClass, 'mt-6 flex flex-col gap-4 p-[30px]']"
          aria-labelledby="course-members-title"
        >
          <div class="flex items-center gap-2">
            <h2 id="course-members-title" class="text-h2-title text-foreground">
              {{ t('adminConsole.course.members') }}
            </h2>
            <CountBadge :count="data.members.length" />
          </div>
          <p v-if="data.members.length === 0" class="text-body-lg text-muted-foreground">
            {{ t('adminConsole.course.noMembers') }}
          </p>
          <div v-else class="-mx-3 overflow-x-auto">
            <table :class="[tableClass.table, 'min-w-[560px]']">
              <thead :class="tableClass.head">
                <tr>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.name') }}</th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.account') }}
                  </th>
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.role') }}</th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.joinedAt') }}
                  </th>
                  <th scope="col" :class="tableClass.th">
                    {{ t('adminConsole.columns.actions') }}
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="member in data.members" :key="member.user.id" :class="tableClass.row">
                  <th scope="row" :class="[tableClass.td, 'font-normal']">
                    <RouterLink
                      :to="{ name: 'AdminUser', params: { userId: member.user.id } }"
                      :class="tableLinkClass"
                    >
                      {{ member.user.name }}
                    </RouterLink>
                  </th>
                  <td :class="tableClass.td">{{ member.user.account_id }}</td>
                  <td :class="tableClass.td">{{ memberRoleLabel(member.role) }}</td>
                  <td :class="[tableClass.td, 'whitespace-nowrap']">
                    {{ formatDate(member.joined_at) || '—' }}
                  </td>
                  <td :class="tableClass.td">
                    <Button
                      variant="destructive"
                      class="px-3 py-1 text-body"
                      :aria-label="
                        t('adminConsole.course.removeMemberAria', { name: member.user.name })
                      "
                      @click="removeTarget = member"
                    >
                      {{ t('adminConsole.course.removeMember') }}
                    </Button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </QueryState>

    <DeleteCourseDialog
      v-model:target="deleteTarget"
      @deleted="router.replace({ name: 'AdminCourses' })"
    />
    <AdminConfirmDialog
      v-model:target="removeTarget"
      :title="t('adminConsole.course.removeConfirmTitle')"
      :description="removeDescription"
      :confirm-text="t('adminConsole.course.removeMember')"
      :action="(member) => adminConsoleApi.removeCourseMember(courseId, member.user.id)"
    />
  </div>
</template>
