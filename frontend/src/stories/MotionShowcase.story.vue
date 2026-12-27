<script setup lang="ts">
/**
 * 動效總覽：把全站有動畫的元件集中在一頁，每一種都能自己點、自己重播。
 * 動畫本體都在 composables/useTactile.ts（v-press、送出漣漪、翻數字、對話框彈出、搖晃、圖示彈出、數字數上去、
 * 甜甜圈、新訊息進場）、main.css（下拉選單展開）、EndingTransition.vue（對話結束轉場）。
 * 電腦設定了「減少動態效果」時這些動畫都會略過，這頁看起來就會全部靜止。
 */
import { ref } from 'vue'
import AppCheckbox from '@/components/common/AppCheckbox.vue'
import ChatBubble from '@/components/common/ChatBubble.vue'
import ChatInput from '@/components/common/ChatInput.vue'
import ConfirmDialog from '@/components/common/ConfirmDialog.vue'
import CopyButton from '@/components/common/CopyButton.vue'
import FormField from '@/components/common/FormField.vue'
import LanguageSwitcher from '@/components/common/LanguageSwitcher.vue'
import OptionGroup from '@/components/common/OptionGroup.vue'
import SpeakButton from '@/components/common/SpeakButton.vue'
import TabNav from '@/components/common/TabNav.vue'
import DonutChart from '@/components/report/DonutChart.vue'
import StatTile from '@/components/report/StatTile.vue'
import { SearchIcon } from '@/components/icons'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { playEndingTransition } from '@/composables/useEndingTransition'
import { messageEnter, prefersReducedMotion } from '@/composables/useTactile'

const reduced = prefersReducedMotion()

// 按鈕
const tab = ref<'all' | 'open' | 'closed'>('all')
const option = ref<'a' | 'b'>('a')

// 輸入框：每按一次就換一則錯誤訊息（錯誤訊息「變成新的」才會搖）
const account = ref('')
const accountError = ref('')
let errorCount = 0
function triggerError() {
  errorCount += 1
  accountError.value = errorCount % 2 ? '請輸入帳號' : '帳號格式不對，請再檢查一次'
}

// 對話輸入列：送出時漣漪＋剩餘回合數往上翻
const draft = ref('')
const remaining = ref(5)
function onSend() {
  draft.value = ''
  remaining.value = remaining.value > 0 ? remaining.value - 1 : 5
}

// 新訊息進場
const messages = ref<{ id: number; from: 'ai' | 'student'; text: string }[]>([
  { id: 1, from: 'ai', text: '你覺得「正義」是什麼？' },
])
let nextId = 2
function addMessage(from: 'ai' | 'student') {
  messages.value.push({
    id: nextId++,
    from,
    text: from === 'ai' ? '可以舉一個生活中的例子嗎？' : '我覺得是每個人都分到一樣多。',
  })
}

// 勾選
const checked = ref(false)

// 對話框
const gentleOpen = ref(false)
const bouncyOpen = ref(false)

// 報告數字與甜甜圈：換 key 讓元件重新掛上，動畫就會重播
const reportKey = ref(0)
</script>

<template>
  <Story
    title="動效總覽（每一種都能自己點）"
    group="tokens"
    :layout="{ type: 'single', iframe: true }"
  >
    <Variant title="說明：怎麼看">
      <div class="space-y-3 bg-background p-6 text-body-lg text-foreground">
        <p>左邊每一項是一種動效，點進去照提示操作就能看到。可以重複點、重複播。</p>
        <p v-if="reduced" class="rounded-lg bg-destructive/20 px-4 py-2">
          你的電腦現在開著「減少動態效果」，所以這頁的動畫都會略過。要看動畫請先到系統設定關掉。
        </p>
        <p class="text-muted-foreground">
          上方工具列可以切換手機／平板／桌機寬度。網站裡使用者開了「減少動態效果」時，這些動畫都會直接跳到最後的樣子。
        </p>
      </div>
    </Variant>

    <Variant title="1. 按鈕按下回彈">
      <div class="space-y-6 bg-background p-6">
        <p class="text-body text-muted-foreground">
          按住滑鼠不放會縮小，放開彈回。用在所有按鈕、分頁、選項、送出鈕。
        </p>
        <div class="flex flex-wrap items-center gap-4">
          <Button size="lg">主要按鈕</Button>
          <Button variant="secondary" size="lg">次要按鈕</Button>
          <Button variant="destructive">刪除</Button>
          <Button variant="ghost">文字按鈕</Button>
        </div>
        <TabNav
          v-model="tab"
          label="分頁示範"
          :items="[
            { key: 'all', label: '全部', count: 12 },
            { key: 'open', label: '進行中', count: 3 },
            { key: 'closed', label: '已結束' },
          ]"
        />
        <OptionGroup
          v-model="option"
          label="選項示範"
          :options="[
            { value: 'a', label: '選項 A' },
            { value: 'b', label: '選項 B' },
          ]"
        />
      </div>
    </Variant>

    <Variant title="2. 輸入框：聚焦光環、錯誤時搖一下">
      <div class="max-w-xl space-y-4 bg-background p-6">
        <p class="text-body text-muted-foreground">
          點進輸入框會出現主色光環；按「觸發錯誤」欄位會左右搖一下（錯誤訊息換成新的才會搖）。
        </p>
        <FormField v-slot="field" label="帳號" :error="accountError">
          <Input v-model="account" v-bind="field" :id="field.id" />
        </FormField>
        <div class="flex gap-3">
          <Button @click="triggerError">觸發錯誤</Button>
          <Button variant="ghost" @click="accountError = ''">清除</Button>
        </div>
      </div>
    </Variant>

    <Variant title="3. 對話輸入列：送出漣漪、回合數翻動">
      <div class="space-y-4 bg-background">
        <p class="p-6 pb-0 text-body text-muted-foreground">
          打字後按 Enter 或送出鈕：送出鈕冒出漣漪、紙飛機飛出再飛回，右邊的剩餘回合數往上翻。
        </p>
        <ChatInput v-model="draft" :remaining="remaining" :total="5" @send="onSend" />
      </div>
    </Variant>

    <Variant title="4. 新訊息進場、AI 思考中">
      <div class="space-y-4 bg-background p-6">
        <div class="flex gap-3">
          <Button @click="addMessage('ai')">導魷說話</Button>
          <Button variant="secondary" @click="addMessage('student')">學生說話</Button>
          <Button variant="ghost" @click="messages = messages.slice(0, 1)">清空</Button>
        </div>
        <TransitionGroup
          tag="div"
          class="flex flex-col gap-6"
          :css="false"
          @before-enter="messageEnter.beforeEnter"
          @enter="messageEnter.enter"
        >
          <ChatBubble v-for="m in messages" :key="m.id" :from="m.from">{{ m.text }}</ChatBubble>
        </TransitionGroup>
        <ChatBubble from="ai" pending />
      </div>
    </Variant>

    <Variant title="5. 勾選、複製、朗讀（圖示動畫）">
      <div class="space-y-6 bg-background p-6">
        <p class="text-body text-muted-foreground">
          勾選和複製完成時圖示會轉一下彈出來；朗讀按鈕播放時會有聲波（需要瀏覽器支援朗讀）。
        </p>
        <AppCheckbox v-model="checked" label="點我勾選" />
        <div class="flex items-center gap-6">
          <CopyButton text="問導魷動效示範" label="複製" done-label="已複製" />
          <SpeakButton id="motion-demo" text="你好，我是導魷。" />
        </div>
      </div>
    </Variant>

    <Variant title="6. 對話框彈出：一般版、慶祝版">
      <div class="flex gap-4 bg-background p-6">
        <Button @click="gentleOpen = true">一般對話框</Button>
        <Button variant="secondary" @click="bouncyOpen = true">慶祝版（達成學習目標）</Button>
        <ConfirmDialog
          v-model:open="gentleOpen"
          title="確定要刪除嗎？"
          description="一般對話框用溫和的彈出。"
          confirm-text="確定"
          cancel-text="取消"
          @confirm="gentleOpen = false"
        />
        <ConfirmDialog
          v-model:open="bouncyOpen"
          bouncy
          centered
          title="達成學習目標！"
          description="值得慶祝的時刻用比較有彈性的彈出。"
          confirm-text="好"
          @confirm="bouncyOpen = false"
        />
      </div>
    </Variant>

    <Variant title="7. 下拉選單往下展開">
      <div class="flex min-h-64 justify-end bg-primary p-4">
        <LanguageSwitcher />
      </div>
    </Variant>

    <Variant title="8. 報告：數字往上數、甜甜圈畫出來">
      <div class="space-y-4 bg-background p-6">
        <Button @click="reportKey++">重播</Button>
        <div :key="reportKey" class="flex flex-wrap items-center gap-6">
          <dl class="grid w-64 grid-cols-2 gap-3">
            <StatTile label="參與人數" value="28 人" :icon="SearchIcon" />
            <StatTile label="平均回合" value="12 回" :icon="SearchIcon" />
          </dl>
          <DonutChart :counts="[12, 9, 7]" :total="28" label="分群比例" />
        </div>
      </div>
    </Variant>

    <Variant title="9. 對話結束轉場">
      <div class="space-y-4 bg-background p-6">
        <p class="text-body text-muted-foreground">
          對話結束、要去報告頁時播放：導魷從左下游到右上，色塊蓋滿畫面再退開，整段約 2.3 秒。
        </p>
        <Button @click="playEndingTransition(() => {})">播放</Button>
      </div>
    </Variant>
  </Story>
</template>
