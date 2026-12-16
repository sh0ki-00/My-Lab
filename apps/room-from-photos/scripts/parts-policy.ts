// 部品の検査の判定。仕様書 9 章の「AI なし」（学習済みのモデルのファイルと、それを動かす部品が 0 個）と、
// 「費用」（有料の部品が 0 個）の検査の芽。禁じる名前の一覧ではなく、許す一覧で見るので、知らない部品が入ると落ちる。
import { isFields } from "../src/shared/narrow.ts";

export interface PartsPolicy {
  readonly allowedLicenses: readonly string[];
  readonly runtimePackages: readonly string[];
  readonly modelFileExtensions: readonly string[];
}

const PACKAGE_DIR = "node_modules/";
const EXACT_VERSION = /^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/;

function readStringList(fields: Readonly<Record<string, unknown>>, key: string): readonly string[] {
  const list = fields[key];
  if (!Array.isArray(list) || !list.every((item): item is string => typeof item === "string")) {
    throw new TypeError(`部品の決まりの ${key} は文字列の配列で書く`);
  }
  return list;
}

export function parsePartsPolicy(value: unknown): PartsPolicy {
  if (!isFields(value)) throw new TypeError("部品の決まりは JSON のオブジェクトで書く");
  return {
    allowedLicenses: readStringList(value, "allowedLicenses"),
    runtimePackages: readStringList(value, "runtimePackages"),
    modelFileExtensions: readStringList(value, "modelFileExtensions"),
  };
}

export function readPackages(lock: unknown): Readonly<Record<string, unknown>> {
  if (!isFields(lock) || !isFields(lock.packages)) throw new TypeError("package-lock.json に packages が無い");
  return lock.packages;
}

function rangedVersions(root: unknown): string[] {
  if (!isFields(root)) return [];
  const declared = { ...(isFields(root.dependencies) ? root.dependencies : {}), ...(isFields(root.devDependencies) ? root.devDependencies : {}) };
  return Object.entries(declared)
    .filter(([, version]) => typeof version !== "string" || !EXACT_VERSION.test(version))
    .map(([name, version]) => `版の固定 ${name}: ${String(version)} は範囲。版を 1 つに固定する`);
}

function packageFindings(path: string, entry: unknown, policy: PartsPolicy): string[] {
  if (!isFields(entry)) return [`部品 ${path} の記録が読めない`];
  const findings: string[] = [];
  const license = typeof entry.license === "string" ? entry.license : "（許諾の記載なし）";
  if (!policy.allowedLicenses.includes(license)) {
    findings.push(`許諾 ${path}: ${license} は許した一覧に無い`);
  }
  const name = path.slice(path.lastIndexOf(PACKAGE_DIR) + PACKAGE_DIR.length);
  if (entry.dev !== true && !policy.runtimePackages.includes(name)) {
    findings.push(`配る部品 ${path} は許した一覧（${policy.runtimePackages.join("、")}）に無い`);
  }
  return findings;
}

export function evaluateParts(lock: unknown, files: readonly string[], policy: PartsPolicy): string[] {
  const packages = readPackages(lock);
  const findings = rangedVersions(packages[""]);
  for (const [path, entry] of Object.entries(packages)) {
    if (path === "") continue;
    findings.push(...packageFindings(path, entry, policy));
  }
  const models = files.filter((file) => policy.modelFileExtensions.some((extension) => file.toLowerCase().endsWith(extension)));
  findings.push(...models.map((file) => `モデル ${file} は学習済みのモデルの形のファイル`));
  return findings;
}
