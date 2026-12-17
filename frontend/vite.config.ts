import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = process.env.GRC_BACKEND_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  // `npm run preview` serve il pacchetto di produzione (stesso CSS compilato del server reale) con gli stessi proxy.
  preview: { port: 4173, proxy: { '/api': backend, '/django-admin': backend, '/static': backend, '/health': backend } },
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
