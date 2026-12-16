// 初期表示の JS の大きさを測る（性能予算: brotli 後 170KB 以内。1KB は 1,000 バイト）。npm run build のあとに回す。
// 入口の塊と、そこから import 文で読む塊を brotli（品質 11）で縮めて足す。後から読む塊は、参考として別に出す。
// 出力: 塊ごとの行、最後に RESULT: PASS|FAIL measure-initial-js の行。上限を超えたら終了コード 1。
import { readdirSync, readFileSync } from "node:fs";
import { brotliCompressSync, constants } from "node:zlib";
import { collectInitialFiles } from "./initial-js.ts";

const DIST_DIR = new URL("../dist/", import.meta.url);
const ENTRY = "index.html";
const BUDGET_BYTES = 170_000;
const BYTES_PER_KB = 1000;

function brotliBytes(relativePath: string): number {
  const source = readFileSync(new URL(relativePath, DIST_DIR));
  return brotliCompressSync(source, { params: { [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY } }).length;
}

function kilobytes(bytes: number): string {
  return (bytes / BYTES_PER_KB).toFixed(1);
}

const manifest: unknown = JSON.parse(readFileSync(new URL(".vite/manifest.json", DIST_DIR), "utf8"));
const initialFiles = collectInitialFiles(manifest, ENTRY);
const initialBytes = initialFiles.reduce((sum, file) => sum + brotliBytes(file), 0);
const laterFiles = readdirSync(new URL("assets/", DIST_DIR))
  .map((name) => `assets/${name}`)
  .filter((file) => file.endsWith(".js") && !initialFiles.includes(file));

for (const file of initialFiles) process.stdout.write(`初期表示 ${file} ${kilobytes(brotliBytes(file))}KB\n`);
for (const file of laterFiles) process.stdout.write(`後から読む ${file} ${kilobytes(brotliBytes(file))}KB\n`);
const verdict = initialBytes <= BUDGET_BYTES ? "PASS" : "FAIL";
process.stdout.write(
  `RESULT: ${verdict} measure-initial-js (初期表示の JS ${kilobytes(initialBytes)}KB、上限 ${kilobytes(BUDGET_BYTES)}KB、brotli 後)\n`,
);
process.exitCode = verdict === "PASS" ? 0 : 1;
