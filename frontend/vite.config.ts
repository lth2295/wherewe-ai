import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
// WhereWe 서버(uvicorn wherewe.api.app:app --port 8000)로 넘길 경로. 주소는 WHEREWE_API 로 바꿀 수 있다.
const target = process.env.WHEREWE_API ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/wherewe': { target, changeOrigin: true },
      '/internal': { target, changeOrigin: true },
    },
  },
})
