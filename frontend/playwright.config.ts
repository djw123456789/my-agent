import { resolve } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

// 仅用于本地与 CI 临时 SQLite 后端进程的测试令牌，不用于任何真实环境。
const E2E_ACCESS_TOKEN = 'e2e-playwright-token-20261221-9f4c2a7b'
const E2E_BACKEND_PORT = 8010
const E2E_FRONTEND_PORT = 5174

const backendUrl = `http://127.0.0.1:${E2E_BACKEND_PORT}`
const frontendUrl = `http://127.0.0.1:${E2E_FRONTEND_PORT}`
// 默认使用系统 Chrome；若 CI runner 未预装可设 PLAYWRIGHT_CHANNEL=chromium 切换内置浏览器。
const browserChannel = process.env.PLAYWRIGHT_CHANNEL?.trim() || 'chrome'

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: frontendUrl,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        channel: browserChannel,
        launchOptions: {
          // 避开系统代理对回环地址请求的干扰
          args: ['--no-proxy-server'],
        },
      },
    },
  ],
  webServer: [
    {
      command: `uv run --locked uvicorn app.main:create_app --factory --host 127.0.0.1 --port ${E2E_BACKEND_PORT}`,
      cwd: '../backend',
      url: `${backendUrl}/health`,
      env: {
        MY_AGENT_ACCESS_TOKEN: E2E_ACCESS_TOKEN,
        MY_AGENT_DB_PATH: resolve(import.meta.dirname, 'test-results', 'chat.sqlite3'),
        MY_AGENT_RESPONDER_MODE: 'fixed',
        MY_AGENT_MAX_INPUT_CHARS: '4000',
        MY_AGENT_REPLY_TIMEOUT_SECONDS: '30',
        MY_AGENT_FIXED_REPLY_DELAY_SECONDS: '0',
        MY_AGENT_LOG_LEVEL: 'WARNING',
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${E2E_FRONTEND_PORT} --strictPort`,
      cwd: '.',
      url: frontendUrl,
      env: {
        MY_AGENT_API_PROXY_TARGET: backendUrl,
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
})
