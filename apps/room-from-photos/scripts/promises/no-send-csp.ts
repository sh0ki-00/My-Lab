// 約束「送らない」の CSP の半分（仕様書 9 章と 6.1 節）。vite build が書いた dist/index.html の meta から CSP を読み、
// connect-src が宛先の一覧と 'self' に一致すること、広い指定が無いこと、ほかの指示子も外を許していないことを見る。
// 先読みの link と meta refresh は no-send-html.ts が見る。通信の記録の半分は、画面の試験 tests/screen/promise-no-send.spec.ts が受け持つ。
import type { Destination } from "../../src/security/csp.ts";
import { evaluateHtmlNavigation, readTags } from "./no-send-html.ts";

const SELF = "'self'";
const NONE = "'none'";
// 外の住所を読む指示子（CSP 3 の fetch directives）。default-src は、書いていない指示子の代わりになる
const FETCH_DIRECTIVES = new Set([
  "default-src",
  "connect-src",
  "script-src",
  "script-src-elem",
  "script-src-attr",
  "style-src",
  "style-src-elem",
  "style-src-attr",
  "img-src",
  "font-src",
  "media-src",
  "object-src",
  "frame-src",
  "child-src",
  "worker-src",
  "manifest-src",
  "prefetch-src",
  "fenced-frame-src",
]);
// default-src に頼れない指示子。書かないと、何でも通る
const REQUIRED_DIRECTIVES = ["default-src", "connect-src", "base-uri", "form-action"];
const URL_DIRECTIVES = new Set([...FETCH_DIRECTIVES, "base-uri", "form-action"]);
// 違反の報告を送る先の指示子。報告そのものが外への送信になる
const REPORT_DIRECTIVES = new Set(["report-uri", "report-to"]);
// 網の上の住所を丸ごと許す書き方
const NETWORK_SCHEMES = new Set(["http:", "https:", "ws:", "wss:", "ftp:"]);
const SCHEME_ONLY = /^[a-z][a-z0-9+.-]*:$/i;
// 信頼したスクリプトが読み込んだスクリプトに、住所の決まりを効かせなくする語
const STRICT_DYNAMIC = "'strict-dynamic'";

export type CspDirectives = ReadonlyMap<string, readonly string[]>;

export function parseCsp(policy: string): { readonly directives: CspDirectives; readonly duplicates: readonly string[] } {
  const directives = new Map<string, readonly string[]>();
  const duplicates: string[] = [];
  for (const part of policy.split(";")) {
    const [name, ...sources] = part.trim().split(/\s+/);
    if (name === undefined || name === "") continue;
    const key = name.toLowerCase();
    // ブラウザは同じ指示子の 2 つ目を捨てる（CSP 3 の 2.2.1 節）
    if (directives.has(key)) duplicates.push(key);
    else directives.set(key, sources);
  }
  return { directives, duplicates };
}

function sourceFinding(directive: string, source: string, allowedOrigins: ReadonlySet<string>): string | undefined {
  const lowered = source.toLowerCase();
  if (source.includes("*")) return `${directive} の ${source} は広い指定（* を含む）`;
  if (NETWORK_SCHEMES.has(lowered)) return `${directive} の ${source} は、その方式の全部の住所を許す広い指定`;
  if (lowered === STRICT_DYNAMIC) return `${directive} の ${source} は、読み込んだスクリプトに住所の決まりを効かせない`;
  if (source.startsWith("'")) return undefined;
  if (SCHEME_ONLY.test(source)) {
    return directive === "connect-src" ? `connect-src の ${source} は、送り先を住所で絞れない指定` : undefined;
  }
  return allowedOrigins.has(source) ? undefined : `${directive} の ${source} は宛先の一覧の外の住所`;
}

function connectSetFindings(sources: readonly string[], expected: readonly string[]): string[] {
  const findings: string[] = [];
  const missing = expected.filter((source) => !sources.includes(source));
  const extra = sources.filter((source) => !expected.includes(source));
  if (missing.length > 0) findings.push(`connect-src に一覧の ${missing.join(" ")} が無い`);
  if (extra.length > 0) findings.push(`connect-src に一覧の外の ${extra.join(" ")} がある`);
  if (new Set(sources).size !== sources.length) findings.push("connect-src に同じ指定が 2 回ある");
  return findings;
}

export function evaluateCsp(policy: string, destinations: readonly Destination[]): string[] {
  const { directives, duplicates } = parseCsp(policy);
  const allowedOrigins = new Set(destinations.map((destination) => destination.origin));
  const findings = duplicates.map((name) => `${name} が 2 回ある。2 つ目はブラウザが捨てる`);
  for (const name of REQUIRED_DIRECTIVES) {
    if (!directives.has(name)) findings.push(`${name} が無い。書かないと、その種類の読み込みと送信が何でも通る`);
  }
  for (const [name, sources] of directives) {
    if (REPORT_DIRECTIVES.has(name)) findings.push(`${name} は違反の報告を ${sources.join(" ")} へ送る`);
    if (!URL_DIRECTIVES.has(name)) continue;
    if (sources.length === 0) findings.push(`${name} に指定が無い`);
    for (const source of sources) {
      const finding = sourceFinding(name, source, allowedOrigins);
      if (finding !== undefined) findings.push(finding);
    }
  }
  const connect = directives.get("connect-src");
  if (connect !== undefined && !connect.includes(NONE)) {
    findings.push(...connectSetFindings(connect, [SELF, ...allowedOrigins]));
  }
  return findings;
}

// head の中に置ける要素。CSP の meta より前に、ほかの要素（img ほか）があると、ブラウザは body を始め、meta は head の外に出て効かない
const HEAD_TAGS = new Set(["html", "head", "meta", "title", "link", "script", "style", "base", "noscript"]);
const LOADERS = new Set(["script", "link"]);

export interface BuiltCsp {
  readonly policies: readonly string[];
  readonly findings: readonly string[];
}

// 配る HTML から CSP の meta を読む。注釈と <template> の中の meta は効かないので数えない（no-send-html.ts の readTags）。
// meta の CSP は、それより後に書いた要素にしか効かないので、script と link より前にあるかも見る
export function readBuiltCsp(html: string): BuiltCsp {
  const tags = readTags(html);
  const cspTags = tags.filter((tag) => tag.name === "meta" && tag.attributes.get("http-equiv")?.toLowerCase() === "content-security-policy");
  const policies = cspTags.map((tag) => tag.attributes.get("content") ?? "");
  const firstPolicyAt = cspTags[0]?.index ?? Number.POSITIVE_INFINITY;
  const findings: string[] = [];
  if (policies.length !== 1) findings.push(`CSP の meta が ${String(policies.length)} 個ある。1 個にする`);
  const before = tags.filter((tag) => tag.index < firstPolicyAt);
  const firstLoader = before.find((tag) => LOADERS.has(tag.name));
  if (firstLoader !== undefined) findings.push(`CSP の meta より前に <${firstLoader.name}> がある。前の要素には CSP が効かない`);
  const bodyTag = cspTags.length === 0 ? undefined : before.find((tag) => !HEAD_TAGS.has(tag.name));
  if (bodyTag !== undefined) findings.push(`CSP の meta より前に <${bodyTag.name}> がある。meta が head の外に出て、CSP が効かない`);
  return { policies, findings };
}

export function evaluateBuiltHtml(html: string, destinations: readonly Destination[]): string[] {
  const built = readBuiltCsp(html);
  return [
    ...built.findings,
    ...built.policies.flatMap((policy) => evaluateCsp(policy, destinations)),
    ...evaluateHtmlNavigation(html, destinations),
  ];
}
