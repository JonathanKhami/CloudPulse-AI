import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:3200'
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH

export default defineConfig({
  testDir: './tests',
  use: {
    baseURL,
    browserName: 'chromium',
    launchOptions: executablePath ? { executablePath } : {},
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command:
        (process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python') +
        ' -m tests.browser_server',
      cwd: '../api',
      url: 'http://127.0.0.1:8210/health',
      gracefulShutdown: { signal: 'SIGINT', timeout: 5000 },
    },
    {
      env: { CLOUDPULSE_API_PORT: '8210', CLOUDPULSE_PREVIEW: '0' },
      // A separate Vite mode keeps the tests independent of an open development server.
      command: 'npm run dev -- --mode e2e --host 127.0.0.1 --port 3200 --strictPort',
      gracefulShutdown: { signal: 'SIGINT', timeout: 5_000 },
      url: baseURL,
    },
  ],
})
