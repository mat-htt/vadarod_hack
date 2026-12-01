import { defineConfig } from '@playwright/test';

// Стенд должен быть запущен: docker compose (http://127.0.0.1:3572) или локально vite (5173) + agent + bank.
// PW_BASE_URL — адрес стенда, OPERATOR_TOKEN — токен оператора для сброса данных перед тестами.
// Браузер — системный Edge/Chrome (PW_CHANNEL=msedge|chrome), скачивать Chromium не нужно.
export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.PW_BASE_URL || 'http://localhost:5173',
    channel: process.env.PW_CHANNEL || 'msedge',
    locale: 'ru-BY',
    timezoneId: 'Europe/Minsk',
  },
});
