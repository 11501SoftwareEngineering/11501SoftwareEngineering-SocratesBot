<script setup lang="ts">
/**
 * 管理員：課程詳情（唯讀）：授課老師，以及探究活動（含對話數）、課程成員（含已退出）兩個表格。
 * API：GET /admin/courses/{id}
 */
import { computed } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { RouterLink, useRoute } from 'vue-router'
import { adminConsoleApi, adminConsoleKeys } from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import CountBadge from '@/components/common/CountBadge.vue'
import QueryState from '@/components/common/QueryState.vue'
import { cardClass, tableClass, tableLinkClass } from '@/lib/ui'
import { formatDate } from '@/lib/utils'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const route = useRoute()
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

        <ul class="mt-4 flex flex-col text-body-lg text-muted-foreground sm:flex-row sm:gap-x-6">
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
            <table :class="[tableClass.table, 'min-w-[640px]']">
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
                  <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.leftAt') }}</th>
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
                  <td :class="[tableClass.td, 'whitespace-nowrap']">
                    {{ formatDate(member.left_at) || '—' }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </QueryState>
  </div>
</template>
