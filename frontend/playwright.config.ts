import { defineConfig, devices } from '@playwright/test'

// Runs against BASE_URL (the live site in CI, or a local dev server).
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000, // the free API instance can take up to a minute to wake up
  expect: { timeout: 60_000 },
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: process.env.BASE_URL ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
})
