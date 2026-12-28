<script setup lang="ts">
import AppBanner from '@/components/common/AppBanner.vue'
/**
 * 新增活動。對應 Figma「P11-1_Teacher_NewActivity」（node 750:2131）、
 * 「P11-1_Teacher_NewActivity_Loading」（node 1022:2995）。
 *   年齡層、回合數、課程描述（最多 6000 字）→「產生設定」
 *   AI 整理時顯示「AI 正在整理活動設定，請稍候…」，按鈕變成「處理中…」
 * 成功後到「確認活動設定」（同一個設定頁，網址帶 ?new=1）。
 *
 * API：POST /courses/{courseId}/topics（docs/API功能規格.md v0.2「建立題目」）
 *   規格還要 content_language、model_id，但 Figma 沒有這兩個欄位：
 *   送目前的介面語言，模型送老師的預設模型（拿得到才送）。
 * AI 費用由課程建立者的 API 金鑰支付。他還沒設定（課程的 ai_key_configured 是 false）時不能送出：
 *   建立者本人：上方提醒並連到「AI 用量與金鑰」設定
 *   助教、共同授課老師：說明要等課程老師設定，自己的金鑰跟這門課無關
 */
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { aiApi, aiKeys } from '@/api/ai'
import { AGE_BANDS, courseKeys, MAX_TURNS, type AgeBand, type MaxTurns } from '@/api/courses'
import { LONG_TEXT_MAX, topicKeys, topicsApi } from '@/api/topics'
import PageTitle from '@/components/common/PageTitle.vue'
import AppSelect from '@/components/form/AppSelect.vue'
import LongTextField from '@/components/form/LongTextField.vue'
import { SpinnerIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { useCourse } from '@/composables/useCourse'
import { useUiLanguage } from '@/composables/useUiLanguage'
import { getApiErrorMessage } from '@/lib/utils'
import { cardClass, pageClass } from '@/lib/ui'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
const courseId = computed(() => String(route.params.courseId ?? ''))
const { data: course } = useCourse(courseId)
const { language } = useUiLanguage()

// 老師的預設模型；助教沒有自己的設定，就用課程的預設模型
const settings = useQuery({ queryKey: aiKeys.settings, queryFn: aiApi.settings, retry: false })
const modelId = computed(
  () => settings.data.value?.default_model?.id ?? course.value?.default_model?.id,
)

const keyMissing = computed(() => course.value?.ai_key_configured === false)
// 自己已經有金鑰卻還是缺，代表這門課是別的老師建立的，設定自己的沒有用
const canSetKey = computed(
  () => course.value?.my_role === 'teacher' && settings.data.value?.configured === false,
)

const form = reactive<{ age_band: AgeBand; max_turns: MaxTurns; course_description: string }>({
  age_band: '16-18',
  max_turns: 10,
  course_description: '',
})
const descriptionError = ref('')
const formError = ref('')

const create = useMutation({
  mutationFn: () =>
    topicsApi.create(courseId.value, {
      age_band: form.age_band,
      max_turns: form.max_turns,
      course_description: form.course_description.trim(),
      content_language: language.value,
      ...(modelId.value ? { model_id: modelId.value } : {}),
    }),
  onSuccess: (result) => {
    queryClient.setQueryData(topicKeys.setup(result.topic_id), result)
    void queryClient.invalidateQueries({ queryKey: courseKeys.topics(courseId.value) })
    void router.replace({
      name: 'TeacherActivitySetup',
      params: { courseId: courseId.value, topicId: result.topic_id },
      query: { new: '1' },
    })
  },
  onError: (err) => (formError.value = getApiErrorMessage(err, t('setup.generateFailed'))),
})

function handleSubmit() {
  descriptionError.value = form.course_description.trim() ? '' : t('setup.descriptionRequired')
  formError.value = ''
  if (!descriptionError.value && !keyMissing.value) create.mutate()
}

const turnOptions = computed(() =>
  MAX_TURNS.map((n) => ({ value: n, label: t('common.turns', { n }) })),
)
</script>

<template>
  <div :class="pageClass">
    <PageTitle
      :title="t('setup.newTitle')"
      :breadcrumbs="[
        { label: t('common.myCourses'), to: { name: 'TeacherCourses' } },
        {
          label: course?.name ?? t('common.course'),
          to: { name: 'TeacherCourse', params: { courseId } },
        },
      ]"
    />
    <form
      :class="[cardClass, 'mt-4 flex flex-col gap-4 p-5 sm:px-8']"
      @submit.prevent="handleSubmit"
    >
      <AppBanner v-if="keyMissing" type="info">
        {{ canSetKey ? t('setup.apiKeyReminder') : t('errors.api.apiKeyMissing') }}
        <RouterLink
          v-if="canSetKey"
          :to="{ name: 'TeacherAiSettings' }"
          class="font-bold underline underline-offset-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          >{{ t('setup.apiKeyReminderLink') }}</RouterLink
        >
      </AppBanner>
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <AppSelect
          v-model="form.age_band"
          :label="t('common.ageBand')"
          :options="AGE_BANDS"
          :disabled="create.isPending.value"
        />
        <AppSelect
          v-model="form.max_turns"
          :label="t('common.turnsLabel')"
          :options="turnOptions"
          :disabled="create.isPending.value"
        />
      </div>
      <LongTextField
        v-model="form.course_description"
        :label="t('setup.courseDescription')"
        :maxlength="LONG_TEXT_MAX"
        :error="descriptionError"
        :disabled="create.isPending.value"
        :rows="7"
        :placeholder="t('setup.descriptionPlaceholder')"
      />
      <p
        v-if="create.isPending.value"
        role="status"
        class="flex items-center gap-2 text-body text-muted-foreground"
      >
        <SpinnerIcon class="animate-spin" /> {{ t('setup.generating') }}
      </p>
      <AppBanner v-if="formError" type="error">{{ formError }}</AppBanner>
      <div class="flex justify-end">
        <Button type="submit" :disabled="create.isPending.value || keyMissing">
          {{ create.isPending.value ? t('common.processing') : t('setup.generate') }}
        </Button>
      </div>
    </form>
  </div>
</template>
