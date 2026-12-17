// 画面の試験の設定。ブラウザは、この機械の /opt/pw-browsers にある Chromium だけを使う（playwright install は打たない）。
// dev の組は npm run dev のサーバーで、空の画面だけを開く（条件 1）。
// preview の組は npm run build で作った配る物を npm run preview で開き、全部の試験を回す（条件 3・5 と、条件 6 の Chromium の分）。
// 約束「送らない」の通信の記録（Issue #84）は、ここでは回さない。npm run check:promises が playwright.promises.config.ts で回す。
import { defineConfig } from "@playwright/test";

const DEV_PORT = 5173;
const PREVIEW_PORT = 4173;
const DEV_URL = `http://127.0.0.1:${String(DEV_PORT)}`;
export const PREVIEW_HOST = `127.0.0.1:${String(PREVIEW_PORT)}`;
export const PREVIEW_URL = `http://${PREVIEW_HOST}`;
const SERVER_START_TIMEOUT_MS = 120_000;
export const PROMISE_NO_SEND_SPEC = /promise-no-send\.spec\.ts$/;
const PREVIEW_COMMAND = `npm run preview -- --port ${String(PREVIEW_PORT)} --strictPort`;
export const PREVIEW_SERVER = {
  command: `npm run build && ${PREVIEW_COMMAND}`,
  url: PREVIEW_URL,
  reuseExistingServer: false,
  timeout: SERVER_START_TIMEOUT_MS,
};
// build をしない preview。約束の入口（check-promises.ts）が先に作った dist を開く。
// 前の回の preview が終わりきる前に立ち上がると、vite の重ね起動の守り（command-lock）で落ちるので、守りを外す。
// 口の重なりは --strictPort が止める
export const PREVIEW_ONLY_SERVER = { ...PREVIEW_SERVER, command: `${PREVIEW_COMMAND} --bypass-lock` };

export default defineConfig({
  testDir: "tests/screen",
  retries: 0,
  workers: 1,
  reporter: "list",
  use: { browserName: "chromium", trace: "off" },
  projects: [
    { name: "dev", testMatch: /empty-screen\.spec\.ts$/, use: { baseURL: DEV_URL } },
    { name: "preview", testIgnore: PROMISE_NO_SEND_SPEC, use: { baseURL: PREVIEW_URL } },
  ],
  webServer: [
    {
      command: `npm run dev -- --port ${String(DEV_PORT)} --strictPort`,
      url: DEV_URL,
      reuseExistingServer: false,
      timeout: SERVER_START_TIMEOUT_MS,
    },
    PREVIEW_SERVER,
  ],
});
