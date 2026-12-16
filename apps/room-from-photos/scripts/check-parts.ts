// 部品の検査（Issue #56 の完了の条件 7）。npm run check:parts で回す。
// package-lock.json の全部の部品の許諾と、配る部品の一覧と、版の固定を見る。
// node_modules と dist の全部のファイルから、学習済みのモデルの形のファイルを探す。
// 出力: 指摘ごとに FAIL の行、最後に RESULT: PASS|FAIL check-parts の行。指摘が 1 件でもあれば終了コード 1。
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { evaluateParts, parsePartsPolicy, readPackages } from "./parts-policy.ts";

const APP_DIR = new URL("../", import.meta.url);
const SCANNED_DIRS = ["node_modules", "dist"];

function readJson(relativePath: string): unknown {
  return JSON.parse(readFileSync(new URL(relativePath, APP_DIR), "utf8"));
}

function listFiles(relativeDir: string): string[] {
  const dir = new URL(`${relativeDir}/`, APP_DIR);
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { recursive: true, encoding: "utf8" }).map((path) => `${relativeDir}/${path}`);
}

const lock = readJson("package-lock.json");
const policy = parsePartsPolicy(readJson("config/parts-policy.json"));
const files = SCANNED_DIRS.flatMap(listFiles);
const findings = evaluateParts(lock, files, policy);
// packages の先頭の "" は、このアプリ自身なので数えない
const packageCount = Object.keys(readPackages(lock)).length - 1;

for (const finding of findings) process.stdout.write(`FAIL check-parts ${finding}\n`);
const verdict = findings.length === 0 ? "PASS" : "FAIL";
process.stdout.write(
  `RESULT: ${verdict} check-parts (部品 ${String(packageCount)} 個、見たファイル ${String(files.length)} 個、指摘 ${String(findings.length)} 件)\n`,
);
process.exitCode = findings.length === 0 ? 0 : 1;
