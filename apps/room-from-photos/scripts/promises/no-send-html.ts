// 約束「送らない」の静的な検査のうち、CSP の外にある抜け道を見る（仕様書 9 章）。CSP の指示子の判定は no-send-csp.ts にある。
// 1. 配る HTML の link の先読み（preconnect・dns-prefetch ほか）と meta refresh の移動。CSP の connect-src では止まらない。
// 2. 配る JS の WebRTC（RTCPeerConnection）。STUN の UDP は CSP でも通信の記録の網でも止まらないので、名前で落とす。
// HTML は注釈と <template> の中身を除いてから読む。どちらの中の要素も、ブラウザは効かせない。
import type { Destination } from "../../src/security/csp.ts";

export interface HtmlTag {
  readonly name: string;
  readonly index: number;
  readonly attributes: ReadonlyMap<string, string>;
}

export interface ScriptFile {
  readonly path: string;
  readonly text: string;
}

const COMMENT = /<!--[\s\S]*?(?:-->|$)/g;
const TEMPLATE = /<template\b[\s\S]*?(?:<\/template\s*>|$)/gi;
const TAG = /<([a-z][a-z0-9-]*)\b[^>]*>/gi;
const ATTRIBUTE = /([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?/g;
const ENTITIES: Readonly<Record<string, string>> = { amp: "&", quot: '"', apos: "'", lt: "<", gt: ">" };
const HEX = 16;
const HEX_PREFIX = "#x";
const DECIMAL = 10;
// 先読みと先の接続で、外の住所へ通信を始める link の rel（HTML の Living Standard の link types）
const FETCHING_RELS = new Set(["preconnect", "dns-prefetch", "prefetch", "preload", "prerender", "modulepreload"]);
const NETWORK_PROTOCOLS = new Set(["http:", "https:", "ws:", "wss:"]);
const ABSOLUTE = /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i;
const REFRESH_URL = /^\s*\d+(?:\.\d*)?\s*[;,]?\s*(?:url\s*=\s*)?(.*)$/i;
const SELF_BASE = "https://self.invalid";
// CSP では止まらない送り方の、配る JS の中の名前
const UNGUARDED_APIS = ["RTCPeerConnection"];

function decodeEntities(text: string): string {
  return text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (whole, code: string) => {
    if (code.toLowerCase().startsWith(HEX_PREFIX)) return String.fromCodePoint(Number.parseInt(code.slice(HEX_PREFIX.length), HEX));
    if (code.startsWith("#")) return String.fromCodePoint(Number.parseInt(code.slice(1), DECIMAL));
    return ENTITIES[code.toLowerCase()] ?? whole;
  });
}

// 注釈と <template> の中身を、同じ長さの空白に替える。位置（index）を元の HTML と揃えるため
export function stripInertHtml(html: string): string {
  const blank = (part: string): string => " ".repeat(part.length);
  return html.replace(COMMENT, blank).replace(TEMPLATE, blank);
}

export function readTags(html: string): HtmlTag[] {
  return [...stripInertHtml(html).matchAll(TAG)].map((match) => {
    const name = (match[1] ?? "").toLowerCase();
    const attributes = new Map<string, string>();
    for (const attribute of match[0].slice(name.length + 1, -1).matchAll(ATTRIBUTE)) {
      const [, key, doubleQuoted, singleQuoted, bare] = attribute;
      if (key !== undefined) attributes.set(key.toLowerCase(), decodeEntities(doubleQuoted ?? singleQuoted ?? bare ?? ""));
    }
    return { name, index: match.index, attributes };
  });
}

// 'self' と宛先の一覧の外の、網の住所か。相対の道は 'self' なので外ではない
export function isOutsideUrl(href: string, destinations: readonly Destination[]): boolean {
  const trimmed = href.trim();
  if (!ABSOLUTE.test(trimmed)) return false;
  const url = new URL(trimmed, SELF_BASE);
  return NETWORK_PROTOCOLS.has(url.protocol) && !destinations.some((destination) => destination.origin === url.origin);
}

function linkFinding(tag: HtmlTag, destinations: readonly Destination[]): string | undefined {
  const rels = (tag.attributes.get("rel") ?? "").toLowerCase().split(/\s+/);
  const rel = rels.find((candidate) => FETCHING_RELS.has(candidate));
  const href = tag.attributes.get("href") ?? "";
  if (rel === undefined || !isOutsideUrl(href, destinations)) return undefined;
  return `link rel=${rel} が宛先の一覧の外の ${href} へ先に通信する。connect-src では止まらない`;
}

function refreshFinding(tag: HtmlTag, destinations: readonly Destination[]): string | undefined {
  if (tag.attributes.get("http-equiv")?.toLowerCase() !== "refresh") return undefined;
  const target = (REFRESH_URL.exec(tag.attributes.get("content") ?? "")?.[1] ?? "").replace(/^['"]|['"]$/g, "");
  if (!isOutsideUrl(target, destinations)) return undefined;
  return `meta refresh が宛先の一覧の外の ${target} へ移る。ページの移動は CSP の外なので止まらない`;
}

export function evaluateHtmlNavigation(html: string, destinations: readonly Destination[]): string[] {
  const findings: string[] = [];
  for (const tag of readTags(html)) {
    const finding = tag.name === "link" ? linkFinding(tag, destinations) : tag.name === "meta" ? refreshFinding(tag, destinations) : undefined;
    if (finding !== undefined) findings.push(finding);
  }
  return findings;
}

export function evaluateScripts(scripts: readonly ScriptFile[]): string[] {
  return scripts.flatMap((script) =>
    UNGUARDED_APIS.filter((api) => script.text.includes(api)).map(
      (api) => `配る JS ${script.path} が ${api} を使う。WebRTC の通信は CSP でも通信の記録でも止まらない`,
    ),
  );
}
