import { defineSetupVue3 } from '@histoire/plugin-vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { i18n } from './i18n'
import './assets/main.css'

// ListCard 的 to 會用到 RouterLink，所以給展示頁一個假的 router
const router = createRouter({
  history: createMemoryHistory(),
  routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
})

// 元件裡的 useI18n()（文字）和 pinia store（語言選單、朗讀）在展示頁也要能用
export const setupVue3 = defineSetupVue3(({ app }) => {
  app.use(router)
  app.use(createPinia())
  app.use(i18n)
})
