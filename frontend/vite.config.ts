import { rm } from 'node:fs/promises'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

/**
 * 這次建置的版本：建置時間（36 進位）。每次建置都不一樣，前端只需要知道「跟自己不同」。
 * 不呼叫 git 等外部指令（SonarCloud S4036），Docker 裡沒有 git 也一樣能用。
 */
function getBuildId() {
  return `t${Date.now().toString(36)}`
}

/**
 * 版本提示用：
 *   - 把版本編進程式（__APP_VERSION__），開發模式固定是 'dev'（前端不檢查新版本）
 *   - build 時輸出 dist/version.json，前端定時抓來和自己的版本比對
 */
function appVersion(): Plugin {
  const buildId = getBuildId()
  return {
    name: 'app-version',
    config(_, { command }) {
      return { define: { __APP_VERSION__: JSON.stringify(command === 'build' ? buildId : 'dev') } }
    },
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'version.json',
        source: JSON.stringify({ version: buildId }),
      })
    },
  }
}

function excludeMockWorker(): Plugin {
  let mockBuild = false
  return {
    name: 'exclude-mock-worker',
    apply: 'build',
    configResolved(config) {
      mockBuild = config.env.VITE_USE_MOCK === 'true'
    },
    async writeBundle(options) {
      if (!mockBuild && options.dir)
        await rm(path.join(options.dir, 'mockServiceWorker.js'), { force: true })
    },
  }
}

export default defineConfig({
  plugins: [vue(), appVersion(), excludeMockWorker()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
})
