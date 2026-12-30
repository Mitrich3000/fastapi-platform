import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// В разработке запросы идут через прокси Vite, поэтому CORS не нужен:
//   /api/*      -> gateway (реестр, меню, прокси к приложениям)
//   /auth-api/* -> auth    (login, /me, админка RBAC) без префикса
// В продакшене те же пути настраиваются на Ingress (values/*.yaml).
const AUTH = process.env.VITE_AUTH_URL || 'http://127.0.0.1:8001'
const GATEWAY = process.env.VITE_GATEWAY_URL || 'http://127.0.0.1:8002'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: GATEWAY, changeOrigin: true },
      '/auth-api': { target: AUTH, changeOrigin: true, rewrite: (p) => p.replace(/^\/auth-api/, '') },
    },
  },
})
