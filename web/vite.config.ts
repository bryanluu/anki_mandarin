import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  // The demo is served from https://bryanluu.github.io/anki_mandarin/, so its files live under that path.
  base: mode === 'demo' ? '/anki_mandarin/' : '/',
  server: {
    // `npm run dev` serves the page with hot reload; the API and the WebSocket go to the Python server
    // (python scripts/study/web_server.py --dev).
    proxy: {
      '/api': 'http://127.0.0.1:8770',
      '/ws': { target: 'ws://127.0.0.1:8770', ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
  },
}))
