import { execSync } from 'node:child_process'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import vue from '@vitejs/plugin-vue'

/** 這次建置的版本：git commit 短碼；沒有 git（例如 Docker 建置）就用建置時間 */
function getBuildId() {
  try {
    const sha = execSync('git rev-parse --short HEAD', { stdio: ['ignore', 'pipe', 'ignore'] })
      .toString()
      .trim()
    if (sha) return sha
  } catch {
    // 沒有 git，改用時間
  }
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

export default defineConfig({
  plugins: [vue(), appVersion()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
})
