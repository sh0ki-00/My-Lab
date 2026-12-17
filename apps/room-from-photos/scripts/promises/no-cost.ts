// 約束「費用 0 円」の判定（仕様書 9 章）。有料の部品が 0 個であることを、許諾と名前の 2 つで見る。
// 許諾: 書いていない・使う権利を与えない・商用を絞る許諾を落とし、許した一覧の外も落とす。
// SPDX の式（MIT OR Apache-2.0 ほか）は、OR はどれか 1 つ、AND と WITH は全部が許した一覧にあれば通す。
// 名前: 許諾は MIT や Apache-2.0 でも、使うと請求が来るサービスの SDK を、禁じた一覧で落とす。
// AWS の SDK は #90 で S3 ほかを使うので丸ごとは禁じず、AI のサービス（Rekognition・Bedrock ほか）だけを一覧で禁じる。
import { findNamedPackages, type LockedPackage } from "./locked-packages.ts";
import type { PromisePolicy } from "./promise-policy.ts";

export interface NoCostResult {
  readonly findings: readonly string[];
  readonly licenseFindings: number;
  readonly paidServiceFindings: number;
}

const EXPRESSION_TOKEN = /\(|\)|[^\s()]+/g;
const OR = "OR";
const AND = "AND";
const WITH = "WITH";

// 大文字と小文字、空白と _ と - の違いを消して比べる（"Commons Clause" と "Commons-Clause" を同じに見る）
function normalizeLicense(text: string): string {
  return text.toLowerCase().replace(/[\s_-]+/g, "-");
}

// SPDX の式を、許した一覧で真か偽かに読む。式 = 項 (OR 項)*、項 = 因子 (AND 因子)*、因子 = ( 式 ) | 名前 (WITH 名前)?
export function isLicenseAllowed(expression: string, allowed: readonly string[]): boolean {
  const tokens = expression.match(EXPRESSION_TOKEN) ?? [];
  let at = 0;
  const next = (): string => tokens[at++] ?? "";
  const peek = (): string => tokens[at] ?? "";
  const factor = (): boolean => {
    const token = next();
    if (token === "(") {
      const inner = anyOf();
      return next() === ")" && inner;
    }
    const isAllowed = token !== "" && allowed.includes(token);
    if (peek() !== WITH) return isAllowed;
    next();
    return allowed.includes(next()) && isAllowed;
  };
  const allOf = (): boolean => {
    let result = factor();
    while (peek() === AND) {
      next();
      result = factor() && result;
    }
    return result;
  };
  const anyOf = (): boolean => {
    let result = allOf();
    while (peek() === OR) {
      next();
      result = allOf() || result;
    }
    return result;
  };
  const result = anyOf();
  return at === tokens.length && result;
}

function licenseFinding(locked: LockedPackage, policy: PromisePolicy): string | undefined {
  const where = `許諾 ${locked.path}@${locked.version}`;
  if (locked.license === undefined || locked.license.trim() === "") return `${where} は許諾の記載が無い`;
  const normalized = normalizeLicense(locked.license);
  const denied = policy.deniedLicenseMarks.find((rule) => normalized.includes(normalizeLicense(rule.mark)));
  if (denied !== undefined) return `${where} の ${locked.license} は ${denied.mark} を含む（${denied.reason}）`;
  if (!isLicenseAllowed(locked.license, policy.allowedLicenses)) {
    return `${where} の ${locked.license} は許した一覧に無い（OR の式はどれか 1 つ、AND と WITH の式は全部が一覧にあれば通る）`;
  }
  return undefined;
}

export function evaluateNoCost(packages: readonly LockedPackage[], policy: PromisePolicy): NoCostResult {
  const licenseFindings = packages
    .map((locked) => licenseFinding(locked, policy))
    .filter((finding): finding is string => finding !== undefined);
  const paidServiceFindings = findNamedPackages(packages, policy.paidServicePackages, "有料のサービス");
  return {
    findings: [...licenseFindings, ...paidServiceFindings],
    licenseFindings: licenseFindings.length,
    paidServiceFindings: paidServiceFindings.length,
  };
}
