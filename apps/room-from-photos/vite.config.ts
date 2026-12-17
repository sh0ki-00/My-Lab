// Vite の設定。HTML の先頭に CSP の meta を入れ、配るときは manifest を残して初期表示の JS を測れるようにする。
// CSP の宛先は config/destinations.json の 1 か所から読む（仕様書 6.1 節）。
// preview のサーバーは、同じ CSP を応答のヘッダーでも送る。meta の CSP は Worker に効かず、ヘッダーなら Worker のファイルにも効くため。
// 本番の配信（#90）でも、同じ形でヘッダーを送る見込み。dist に束ねた部品は .vite/bundled-packages.json に記録し、約束の検査が読む。
import { fileURLToPath } from "node:url";
import { defineConfig, type Plugin } from "vite";
import { loadDestinations } from "./config/destinations.ts";
import { bundledPackagesPlugins } from "./scripts/promises/bundled-packages.ts";
import { buildCsp } from "./src/security/csp.ts";

const APP_DIR = fileURLToPath(new URL("./", import.meta.url));
const POLICY = buildCsp(loadDestinations());

function contentSecurityPolicy(): Plugin {
  return {
    name: "room-content-security-policy",
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: POLICY }, injectTo: "head-prepend" },
    ],
  };
}

const bundled = bundledPackagesPlugins(APP_DIR);

export default defineConfig({
  plugins: [contentSecurityPolicy(), bundled.main],
  // three.js は後から読む塊だが、開発のサーバーでは最初に束ねておき、読んだときのページの読み直しを防ぐ
  optimizeDeps: { include: ["three"] },
  worker: { format: "es", plugins: () => [bundled.worker()] },
  build: { manifest: true, target: "es2023" },
  preview: { headers: { "Content-Security-Policy": POLICY } },
});
