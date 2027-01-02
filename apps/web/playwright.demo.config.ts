import { defineConfig } from '@playwright/test'
import config from './playwright.config'

// Exercise the same launcher used in the interview guide, independently of the test API.
const baseURL = 'http://127.0.0.1:3210'
export default defineConfig({
  ...config,
  testMatch: '**/walkthrough.demo.ts',
  use: { ...config.use, baseURL },
  timeout: 75000,
  webServer: {
    cwd: '../..',
    command: 'python3 scripts/dev.py --demo --port 3210 --api-port 8220',
    env: { BROWSER: 'true %s', CLOUDPULSE_PREVIEW: '0' },
    url: baseURL + '/health',
    timeout: 240000,
    gracefulShutdown: { signal: 'SIGINT', timeout: 10000 },
  },
})
