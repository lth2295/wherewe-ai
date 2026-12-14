import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// WhereWe 서버(uvicorn wherewe.api.app:app --port 8000)로 넘길 경로. 주소는 WHEREWE_API 로 바꿀 수 있다.
const target = process.env.WHEREWE_API ?? 'http://127.0.0.1:8000'

export default defineConfig({
  // 정적 시연판은 GitHub Pages 의 하위 경로(/wherewe-ai/)에서 돈다 (.github/workflows/pages.yml 이 BASE_PATH 를 준다)
  base: process.env.BASE_PATH ?? '/',
  plugins: [react()],
  server: {
    proxy: {
      '/wherewe': { target, changeOrigin: true },
      '/internal': { target, changeOrigin: true },
    },
  },
})
