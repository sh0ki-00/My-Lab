// package-lock.json の部品を、約束の検査で照らせる形に直す。名前の照合と版の比べ方もここに置く。
import { isFields, type Fields } from "../../src/shared/narrow.ts";
import { readPackages } from "../parts-policy.ts";
import type { NameRule } from "./promise-policy.ts";

export interface LockedPackage {
  readonly path: string;
  // 置いた名前と、npm の別名（"x": "npm:onnxruntime-web@1"）で入れたときの本当の名前。照合は両方で行う
  readonly names: readonly string[];
  readonly version: string;
  readonly license: string | undefined;
  // 開発のときだけ入る部品か。配る部品の許した一覧と比べるときに使う
  readonly dev: boolean;
}

const PACKAGE_DIR = "node_modules/";
const WILDCARD = "*";
const VERSION_PART = /^(\d+)\.(\d+)\.(\d+)/;

// file: で入れた部品は、node_modules の項目が link: true と resolved（置き場の道）だけを持ち、
// 本当の名前・版・許諾は resolved の先の項目にある。その項目の欄を読む
function followLink(packages: Readonly<Record<string, unknown>>, entry: unknown): Fields {
  const fields = isFields(entry) ? entry : {};
  if (fields.link !== true || typeof fields.resolved !== "string") return fields;
  const target = packages[fields.resolved];
  return isFields(target) ? { ...target, dev: fields.dev } : fields;
}

export function listLockedPackages(lock: unknown): LockedPackage[] {
  const packages = readPackages(lock);
  return Object.entries(packages)
    .filter(([path]) => path.includes(PACKAGE_DIR))
    .map(([path, entry]) => {
      const fields = followLink(packages, entry);
      const installedName = path.slice(path.lastIndexOf(PACKAGE_DIR) + PACKAGE_DIR.length);
      const realName = typeof fields.name === "string" ? fields.name : installedName;
      return {
        path,
        names: realName === installedName ? [installedName] : [installedName, realName],
        version: typeof fields.version === "string" ? fields.version : "",
        license: typeof fields.license === "string" ? fields.license : undefined,
        dev: fields.dev === true,
      };
    });
}

// link: true の部品の置き場（lock の resolved の道）。中のファイルは node_modules の外にあるので、別に読む
export function listLinkedDirs(lock: unknown): string[] {
  return Object.values(readPackages(lock))
    .filter(isFields)
    .filter((entry) => entry.link === true && typeof entry.resolved === "string")
    .map((entry) => String(entry.resolved));
}

export function matchesPattern(pattern: string, name: string): boolean {
  return pattern.endsWith(WILDCARD) ? name.startsWith(pattern.slice(0, -WILDCARD.length)) : name === pattern;
}

// 版を「大.中.小」の 3 つの数で比べる。読めない版は、禁じる側に倒すために、どの版よりも新しいとみなす
export function isAtLeast(version: string, floor: string): boolean {
  const have = VERSION_PART.exec(version);
  const need = VERSION_PART.exec(floor);
  if (have === null || need === null) return true;
  for (let index = 1; index < have.length; index += 1) {
    const difference = Number(have[index]) - Number(need[index]);
    if (difference !== 0) return difference > 0;
  }
  return true;
}

export function findNamedPackages(packages: readonly LockedPackage[], rules: readonly NameRule[], label: string): string[] {
  const findings: string[] = [];
  for (const locked of packages) {
    const rule = rules.find(
      (candidate) =>
        locked.names.some((name) => matchesPattern(candidate.pattern, name)) &&
        (candidate.fromVersion === undefined || isAtLeast(locked.version, candidate.fromVersion)),
    );
    if (rule !== undefined) {
      findings.push(`${label} ${locked.path}@${locked.version} は禁じた名前 ${rule.pattern} に当たる（${rule.reason}）`);
    }
  }
  return findings;
}
