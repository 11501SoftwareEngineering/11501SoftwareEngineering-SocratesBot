<script setup lang="ts">
/**
 * 管理員：課程管理（所有課程）。表格每列一門課，可以搜尋課程名稱、分頁、刪除課程，點課程名稱看成員和活動。
 * 搜尋和頁碼放在網址（?q=&page=）。
 * API：GET /admin/courses、DELETE /admin/courses/{id}
 */
import { computed, ref, watch } from 'vue'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { refDebounced } from '@vueuse/core'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  ADMIN_PAGE_SIZE,
  adminConsoleApi,
  adminConsoleKeys,
  type AdminCourse,
} from '@/api/adminConsole'
import AdminPageTitle from '@/components/admin/AdminPageTitle.vue'
import AdminPagination from '@/components/admin/AdminPagination.vue'
import DeleteCourseDialog from '@/components/admin/DeleteCourseDialog.vue'
import CountBadge from '@/components/common/CountBadge.vue'
import QueryState from '@/components/common/QueryState.vue'
import SearchInput from '@/components/common/SearchInput.vue'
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

const page = computed<number>({
  get: () => Math.max(1, Number(route.query.page) || 1),
  set: (value) => setQuery({ page: value > 1 ? String(value) : undefined }),
})

const keyword = ref(typeof route.query.q === 'string' ? route.query.q : '')
const debouncedKeyword = refDebounced(keyword, 300)
watch(debouncedKeyword, (q) => setQuery({ q: q.trim() || undefined, page: undefined }))

const params = computed(() => ({
  q: typeof route.query.q === 'string' ? route.query.q : undefined,
  page: page.value,
  page_size: ADMIN_PAGE_SIZE,
}))

const { data, isPending, error, refetch } = useQuery({
  queryKey: computed(() => adminConsoleKeys.courses(params.value)),
  queryFn: () => adminConsoleApi.getCourses(params.value),
  placeholderData: keepPreviousData,
})
const items = computed(() => data.value?.items ?? [])

const deleteTarget = ref<AdminCourse | null>(null)
</script>

<template>
  <div class="flex flex-col gap-6">
    <AdminPageTitle :title="t('adminConsole.courses.title')">
      <template #after-title>
        <CountBadge v-if="data" :count="data.total" />
      </template>
    </AdminPageTitle>

    <section :class="[cardClass, 'flex flex-col gap-4 p-[30px]']">
      <SearchInput v-model="keyword" :label="t('adminConsole.courses.search')" />
      <QueryState
        :loading="isPending"
        :error="error"
        :empty="items.length === 0"
        :empty-text="keyword ? t('adminConsole.courses.notFound') : t('adminConsole.courses.empty')"
        :error-text="t('adminConsole.courses.loadError')"
        @retry="refetch()"
      >
        <div class="-mx-3 overflow-x-auto">
          <table :class="[tableClass.table, 'min-w-[720px]']">
            <thead :class="tableClass.head">
              <tr>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.course') }}</th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.creator') }}</th>
                <th scope="col" :class="tableClass.th">
                  {{ t('adminConsole.columns.students') }}
                </th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.topics') }}</th>
                <th scope="col" :class="tableClass.th">
                  {{ t('adminConsole.columns.createdAt') }}
                </th>
                <th scope="col" :class="tableClass.th">{{ t('adminConsole.columns.actions') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="course in items" :key="course.id" :class="tableClass.row">
                <th scope="row" :class="[tableClass.td, 'font-normal']">
                  <RouterLink
                    :to="{ name: 'AdminCourse', params: { courseId: course.id } }"
                    :class="tableLinkClass"
                  >
                    {{ course.name }}
                  </RouterLink>
                </th>
                <td :class="tableClass.td">
                  <RouterLink
                    :to="{ name: 'AdminUser', params: { userId: course.creator.id } }"
                    :class="tableLinkClass"
                  >
                    {{ course.creator.name }}
                  </RouterLink>
                </td>
                <td :class="tableClass.td">{{ course.student_count }}</td>
                <td :class="tableClass.td">{{ course.topic_count }}</td>
                <td :class="[tableClass.td, 'whitespace-nowrap']">
                  {{ formatDate(course.created_at) }}
                </td>
                <td :class="tableClass.td">
                  <Button
                    variant="destructive"
                    class="px-3 py-1 text-body"
                    :aria-label="t('adminConsole.course.deleteAria', { name: course.name })"
                    @click="deleteTarget = course"
                  >
                    {{ t('common.delete') }}
                  </Button>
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

    <DeleteCourseDialog v-model:target="deleteTarget" />
  </div>
</template>
