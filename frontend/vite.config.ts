import react from '@vitejs/plugin-react'
import { configDefaults, defineConfig } from 'vitest/config'

// 允许端到端测试通过环境变量指向独立后端端口；默认保持本地开发使用的 8000。
const apiProxyTarget = process.env.MY_AGENT_API_PROXY_TARGET ?? 'http://127.0.0.1:8000'

// 开发时将健康检查与业务接口代理到本地 FastAPI，避免浏览器跨域并贴近生产同源访问方式。
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/health': {
        target: apiProxyTarget,
        changeOrigin: true,
      },
      '/api': {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    css: false,
    // 端到端用例由 Playwright 运行，不纳入 Vitest
    exclude: [...configDefaults.exclude, 'tests/e2e/**'],
  },
})
