// 約束「送らない」の通信の記録（Issue #84）だけを回す画面の試験の設定。npm run check:promises が --config で渡す。
// 入口が先に vite build で作った dist を、npm run preview だけで開く（build を重ねない）。dev のサーバーは立てない。
// ブラウザの代理を、何も待ち受けていない口（127.0.0.1 の 9 番）に向ける。配信の住所の外への接続は、代理につなげずに全部落ちる。
// route と routeWebSocket が止められない接続（Worker の中の WebSocket ほか）も、外へ出ないようにするため。
// <-loopback> は、127.0.0.1 を代理に通さない Chromium の決まりを外す書き方で、配信の住所だけを代理の外に戻す。
import { defineConfig } from "@playwright/test";
import { PREVIEW_HOST, PREVIEW_ONLY_SERVER, PREVIEW_URL, PROMISE_NO_SEND_SPEC } from "./playwright.config.ts";

const CLOSED_PROXY = "http://127.0.0.1:9";

export default defineConfig({
  testDir: "tests/screen",
  testMatch: PROMISE_NO_SEND_SPEC,
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    browserName: "chromium",
    trace: "off",
    baseURL: PREVIEW_URL,
    proxy: { server: CLOSED_PROXY, bypass: `<-loopback>,${PREVIEW_HOST}` },
  },
  projects: [{ name: "promise-no-send" }],
  webServer: [PREVIEW_ONLY_SERVER],
});
