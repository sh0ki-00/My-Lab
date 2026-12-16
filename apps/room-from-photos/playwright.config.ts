// 画面の試験の設定。ブラウザは、この機械の /opt/pw-browsers にある Chromium だけを使う（playwright install は打たない）。
// dev の組は npm run dev のサーバーで、空の画面だけを開く（条件 1）。
// preview の組は npm run build で作った配る物を npm run preview で開き、全部の試験を回す（条件 3・5 と、条件 6 の Chromium の分）。
import { defineConfig } from "@playwright/test";

const DEV_PORT = 5173;
const PREVIEW_PORT = 4173;
const DEV_URL = `http://127.0.0.1:${String(DEV_PORT)}`;
const PREVIEW_URL = `http://127.0.0.1:${String(PREVIEW_PORT)}`;
const SERVER_START_TIMEOUT_MS = 120_000;

export default defineConfig({
  testDir: "tests/screen",
  retries: 0,
  workers: 1,
  reporter: "list",
  use: { browserName: "chromium", trace: "off" },
  projects: [
    { name: "dev", testMatch: /empty-screen\.spec\.ts$/, use: { baseURL: DEV_URL } },
    { name: "preview", use: { baseURL: PREVIEW_URL } },
  ],
  webServer: [
    {
      command: `npm run dev -- --port ${String(DEV_PORT)} --strictPort`,
      url: DEV_URL,
      reuseExistingServer: false,
      timeout: SERVER_START_TIMEOUT_MS,
    },
    {
      command: `npm run build && npm run preview -- --port ${String(PREVIEW_PORT)} --strictPort`,
      url: PREVIEW_URL,
      reuseExistingServer: false,
      timeout: SERVER_START_TIMEOUT_MS,
    },
  ],
});
