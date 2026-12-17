// 約束の検査の入口（Issue #84、仕様書 9 章の「AI なし」「送らない」「費用」）。npm run check:promises で回し、npm test が最初に回す。
// 毎回 vite build で dist を作り直してから見る（古い dist を見ないため）。作れなければ、その誤りを書いて落ちる。
// 画面の試験は、この dist を build し直さずに開く（playwright.promises.config.ts）。
// 出力: 指摘ごとに FAIL の行、最後に約束ごとに RESULT: PASS|FAIL promise-<名前> の行を 3 つ。1 つでも FAIL なら終了コード 1。
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadDestinations } from "../config/destinations.ts";
import { BUNDLED_RECORD_FILE, parseBundledModules, type BundledModules } from "./promises/bundled-packages.ts";
import { readFileHeads } from "./promises/file-heads.ts";
import { listLinkedDirs, listLockedPackages, type LockedPackage } from "./promises/locked-packages.ts";
import { evaluateNoAi } from "./promises/no-ai.ts";
import { evaluateNoCost } from "./promises/no-cost.ts";
import { evaluateBuiltHtml } from "./promises/no-send-csp.ts";
import { evaluateScripts } from "./promises/no-send-html.ts";
import { parsePromisePolicy, type PromisePolicy } from "./promises/promise-policy.ts";
import { evaluateRuntimeList, type RuntimeListResult } from "./promises/runtime-packages.ts";
import { parseTrafficRecord, RECORD_DIR_VARIABLE, trafficFindings, type TrafficRecord } from "./promises/traffic-record.ts";

interface Verdict {
  readonly name: string;
  readonly findings: readonly string[];
  readonly summary: string;
}

const APP_DIR = fileURLToPath(new URL("../", import.meta.url));
const BIN_DIR = join(APP_DIR, "node_modules", ".bin");
const DIST_DIR = "dist";
const BUILT_HTML = join(APP_DIR, DIST_DIR, "index.html");
const BUNDLED_RECORD = join(APP_DIR, DIST_DIR, BUNDLED_RECORD_FILE);
const SCRIPT_SUFFIXES = [".js", ".mjs"];
// package-lock.json と、npm が実際に入れた木の記録 node_modules/.package-lock.json の両方を照らす
const LOCK_FILES = ["package-lock.json", join("node_modules", ".package-lock.json")];
const SCANNED_DIRS = [DIST_DIR, "node_modules"];
const RECORD_FILES = ["csp.json", "no-csp.json"];
const TAIL_LINES = 20;

function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, "utf8"));
}

function elapsedSince(startedAt: number): string {
  return `${String(Math.round(performance.now() - startedAt))}ms`;
}

function buildDist(): readonly string[] {
  rmSync(BUILT_HTML, { force: true });
  const build = spawnSync(join(BIN_DIR, "vite"), ["build"], { cwd: APP_DIR, encoding: "utf8" });
  if (build.status !== 0) {
    const tail = `${build.stdout}\n${build.stderr}`.trim().split("\n").slice(-TAIL_LINES).join(" / ");
    return [`dist を作れない。vite build が終了コード ${String(build.status)} で終わった: ${tail}`];
  }
  return existsSync(BUILT_HTML) ? [] : ["dist/index.html が無い。vite build の出力の置き場を確かめる"];
}

interface Inputs {
  readonly packages: readonly LockedPackage[];
  // file: で入れた部品の置き場。中のファイルは node_modules の外にあるので、別に読む
  readonly linkedDirs: readonly string[];
  readonly policy: PromisePolicy;
  readonly runtimeList: RuntimeListResult;
}

function readBundledModules(): { readonly bundled: BundledModules; readonly findings: readonly string[] } {
  if (!existsSync(BUNDLED_RECORD)) return { bundled: { packages: [], outsideFiles: [] }, findings: [`${BUNDLED_RECORD_FILE} が無い。vite.config.ts の束ねた部品の記録の plugin を確かめる`] };
  return { bundled: parseBundledModules(readJson(BUNDLED_RECORD)), findings: [] };
}

function readInputs(): Inputs & { readonly bundledFindings: readonly string[] } {
  const unique = new Map<string, LockedPackage>();
  const linkedDirs = new Set<string>();
  for (const lockFile of LOCK_FILES) {
    const path = join(APP_DIR, lockFile);
    if (!existsSync(path)) continue;
    const lock = readJson(path);
    for (const locked of listLockedPackages(lock)) unique.set(`${locked.path}@${locked.version}`, locked);
    for (const dir of listLinkedDirs(lock)) linkedDirs.add(dir);
  }
  const packages = [...unique.values()];
  const policy = parsePromisePolicy(readJson(join(APP_DIR, "config", "parts-policy.json")));
  const { bundled, findings } = readBundledModules();
  return { packages, linkedDirs: [...linkedDirs], policy, runtimeList: evaluateRuntimeList(packages, bundled, policy), bundledFindings: findings };
}

function runtimeSummary(runtimeList: RuntimeListResult): string {
  return `一覧の外の配る部品 ${String(runtimeList.lockFindings)} 個・dist に束ねた一覧の外 ${String(runtimeList.bundledFindings)} 個`;
}

function checkNoAi(inputs: Inputs, buildFindings: readonly string[]): Verdict {
  const startedAt = performance.now();
  const files = readFileHeads(APP_DIR, [...SCANNED_DIRS, ...inputs.linkedDirs], [DIST_DIR]);
  const { findings, counts } = evaluateNoAi(inputs.packages, files, inputs.policy);
  const distFiles = files.filter((file) => file.path.startsWith(DIST_DIR)).length;
  return {
    name: "promise-no-ai",
    findings: [...buildFindings, ...findings, ...inputs.runtimeList.findings],
    summary:
      `部品 ${String(inputs.packages.length)} 個で禁じた名前 ${String(counts.packageFindings)} 個・${runtimeSummary(inputs.runtimeList)}、` +
      `dist と node_modules のファイル ${String(files.length)} 個（dist ${String(distFiles)} 個）で拡張子 ${String(counts.extensionFindings)} 個・` +
      `部品のファイル名 ${String(counts.fileNameFindings)} 個・先頭の印 ${String(counts.signatureFindings)} 個・埋めた印 ${String(counts.embeddedFindings)} 個、` +
      elapsedSince(startedAt),
  };
}

function checkNoCost(inputs: Inputs): Verdict {
  const result = evaluateNoCost(inputs.packages, inputs.policy);
  return {
    name: "promise-no-cost",
    findings: [...result.findings, ...inputs.runtimeList.findings],
    summary:
      `部品 ${String(inputs.packages.length)} 個で許諾の指摘 ${String(result.licenseFindings)} 件、` +
      `有料のサービスの SDK ${String(result.paidServiceFindings)} 個（禁じた名前 ${String(inputs.policy.paidServicePackages.length)} 行）、${runtimeSummary(inputs.runtimeList)}`,
  };
}

function readBuiltScripts(): { readonly path: string; readonly text: string }[] {
  const dir = join(APP_DIR, DIST_DIR);
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { recursive: true, encoding: "utf8" })
    .filter((path) => SCRIPT_SUFFIXES.some((suffix) => path.endsWith(suffix)))
    .map((path) => ({ path: join(DIST_DIR, path), text: readFileSync(join(dir, path), "utf8") }));
}

function runTrafficRecord(): { readonly findings: string[]; readonly records: TrafficRecord[] } {
  const recordDir = mkdtempSync(join(tmpdir(), "promise-no-send-"));
  try {
    const run = spawnSync(join(BIN_DIR, "playwright"), ["test", "--config", "playwright.promises.config.ts"], {
      cwd: APP_DIR,
      stdio: "inherit",
      env: { ...process.env, [RECORD_DIR_VARIABLE]: recordDir },
    });
    const findings = run.status === 0 ? [] : [`画面の試験 promise-no-send が終了コード ${String(run.status)} で落ちた`];
    const written = readdirSync(recordDir);
    const records = RECORD_FILES.filter((file) => written.includes(file)).map((file) =>
      parseTrafficRecord(readJson(join(recordDir, file))),
    );
    if (records.length !== RECORD_FILES.length) findings.push(`通信の記録が ${String(records.length)} 個しか無い（${String(RECORD_FILES.length)} 個のはず）`);
    for (const record of records) findings.push(...trafficFindings(record));
    return { findings, records };
  } finally {
    rmSync(recordDir, { recursive: true, force: true });
  }
}

function checkNoSend(buildFindings: readonly string[]): Verdict {
  const destinations = loadDestinations();
  const htmlFindings = existsSync(BUILT_HTML) ? evaluateBuiltHtml(readFileSync(BUILT_HTML, "utf8"), destinations) : [];
  const scripts = readBuiltScripts();
  const scriptFindings = evaluateScripts(scripts);
  const traffic = runTrafficRecord();
  const operations = traffic.records[0]?.operations.length ?? 0;
  const perMode = traffic.records
    .map(
      (record) =>
        `${record.mode}: 要求 ${String(record.requests.length)} 回・外 ${String(record.outside.length)} 回・外への移動 ${String(record.navigations.length)} 回・` +
        `Worker ${String(record.workers)} 個・包んだ API の呼び出し ${String(record.guardedCalls.length)} 回`,
    )
    .join("、");
  return {
    name: "promise-no-send",
    findings: [...buildFindings, ...htmlFindings, ...scriptFindings, ...traffic.findings],
    summary:
      `dist の HTML の指摘 ${String(htmlFindings.length)} 件（connect-src は 'self' と宛先 ${String(destinations.length)} 個）、` +
      `dist の JS ${String(scripts.length)} 個で WebRTC ${String(scriptFindings.length)} 件、` +
      `画面の操作 ${String(operations)} 個と時計の 10 分を 2 通りで回した通信（${perMode}）`,
  };
}

function report(verdict: Verdict): boolean {
  for (const finding of verdict.findings) process.stdout.write(`FAIL ${verdict.name} ${finding}\n`);
  const isPass = verdict.findings.length === 0;
  process.stdout.write(`RESULT: ${isPass ? "PASS" : "FAIL"} ${verdict.name} (${verdict.summary})\n`);
  return isPass;
}

const buildFindings = buildDist();
const inputs = readInputs();
const distFindings = [...buildFindings, ...inputs.bundledFindings];
const verdicts = [checkNoAi(inputs, distFindings), checkNoSend(buildFindings), checkNoCost(inputs)];
process.stdout.write("\n");
const results = verdicts.map(report);
process.exitCode = results.every(Boolean) ? 0 : 1;
