import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Only the local development server forwards host telemetry. Never expose
// process names through a shared development preview.
const local =
  process.env.CLOUDPULSE_PREVIEW !== '1' &&
  process.argv.every((arg, i, args) => {
    if (arg !== '--host' && !arg.startsWith('--host=')) return true
    const host = arg === '--host' ? args[i + 1] : arg.slice(7)
    return ['127.0.0.1', 'localhost', '::1'].includes(host)
  })

const apiPort = process.env.CLOUDPULSE_API_PORT ?? '8100'
if (!/^\d{1,5}$/.test(apiPort) || Number(apiPort) < 1 || Number(apiPort) > 65535)
  throw new Error('Invalid API port')
const api = 'http://127.0.0.1:' + apiPort

export default defineConfig({
  cacheDir: 'node_modules/.vite-' + apiPort,
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  define: {
    __LOCAL_FEED__: JSON.stringify(local),
    __SANDBOX_DEMO__: JSON.stringify(local && process.env.CLOUDPULSE_DEMO === '1'),
  },
  server: {
    port: 3000,
    host: '127.0.0.1',
    strictPort: true,
    proxy: {
      ...(local ? { '/api': { target: api, ws: true, changeOrigin: false } } : {}),
      '/health': api,
    },
  },
})
