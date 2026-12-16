import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.GRC_BACKEND_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': backend,
      '/django-admin': backend,
      '/static': backend,
      '/health': backend,
    },
  },
})
