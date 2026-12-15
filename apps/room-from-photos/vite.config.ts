// Vite の設定。HTML の先頭に CSP の meta を入れ、配るときは manifest を残して初期表示の JS を測れるようにする。
// CSP の宛先は config/destinations.json の 1 か所から読む（仕様書 6.1 節）。
import { defineConfig, type Plugin } from "vite";
import { loadDestinations } from "./config/destinations.ts";
import { buildCsp } from "./src/security/csp.ts";

function contentSecurityPolicy(): Plugin {
  const policy = buildCsp(loadDestinations());
  return {
    name: "room-content-security-policy",
    transformIndexHtml: () => [
      { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: policy }, injectTo: "head-prepend" },
    ],
  };
}

export default defineConfig({
  plugins: [contentSecurityPolicy()],
  // three.js は後から読む塊だが、開発のサーバーでは最初に束ねておき、読んだときのページの読み直しを防ぐ
  optimizeDeps: { include: ["three"] },
  worker: { format: "es" },
  build: { manifest: true, target: "es2023" },
});
