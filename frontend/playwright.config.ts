import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.E2E_URL || 'http://127.0.0.1:3471',
    channel: process.env.E2E_BROWSER || undefined,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    reducedMotion: 'reduce',
    viewport: { width: 1440, height: 900 },
  },
});
