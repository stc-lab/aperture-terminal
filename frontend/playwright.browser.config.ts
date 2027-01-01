import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'e2e-browser',
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 30_000 },
  use: { baseURL: 'http://127.0.0.1:8766/terminal/', viewport: { width: 1600, height: 950 }, launchOptions: process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {} },
  webServer: { command: `${process.env.PYTHON ?? 'python'} ../backend/tests/serve_browser.py 8766`, url: 'http://127.0.0.1:8766/terminal/', reuseExistingServer: false },
})
