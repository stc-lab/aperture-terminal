import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  use: { baseURL: 'http://127.0.0.1:8765', viewport: { width: 1600, height: 950 }, launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {} },
  webServer: { command: `${process.env.PYTHON ?? 'python'} ../backend/tests/serve_fakeworld.py 8765`, url: 'http://127.0.0.1:8765/api/meta', reuseExistingServer: false },
})
