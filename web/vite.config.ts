import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// `npm run dev:mock` (vite --mode mock) включает VITE_MOCK=1 без переменных окружения,
// так одинаково работает и в bash, и в PowerShell. `VITE_MOCK=1 npm run dev` тоже работает.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  define: mode === 'mock' ? { 'import.meta.env.VITE_MOCK': JSON.stringify('1') } : {},
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
    },
    fs: {
      // разрешаем импорт ../contracts/fixtures/*.jsonl для режима заглушек
      allow: ['..'],
    },
  },
}))
