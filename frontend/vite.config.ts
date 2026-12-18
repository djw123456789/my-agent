import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// 开发时将公开健康检查代理到本地 FastAPI，避免浏览器跨域并贴近生产同源访问方式。
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/health': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    css: false,
  },
})
