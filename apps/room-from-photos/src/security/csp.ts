// CSP（ブラウザが読み込む先と送る先の決まり）を、宛先の一覧から作る。仕様書 6.1 節と 12 章の「送り先」。
// 一覧は config/destinations.json の 1 か所にあり、HTML に入れる CSP と試験が同じ一覧を読む。
import { isFields } from "../shared/narrow.ts";

export interface Destination {
  readonly name: string;
  readonly origin: string;
}

const WILDCARD = "*";

export function buildCsp(destinations: readonly Destination[]): string {
  const connectSources = ["'self'", ...destinations.map((destination) => destination.origin)].join(" ");
  return [
    "default-src 'self'",
    `connect-src ${connectSources}`,
    "img-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
  ].join("; ");
}

export function parseDestinations(value: unknown): readonly Destination[] {
  if (!isFields(value) || !Array.isArray(value.destinations)) {
    throw new TypeError("宛先の一覧は { \"destinations\": [ … ] } の形で書く");
  }
  const entries: readonly unknown[] = value.destinations;
  return entries.map(parseDestination);
}

function parseDestination(entry: unknown): Destination {
  if (!isFields(entry) || typeof entry.name !== "string" || typeof entry.origin !== "string") {
    throw new TypeError("宛先は name と origin の 2 つの文字列で書く");
  }
  const { name, origin } = entry;
  // * は攻撃者の置き場への送信も通すので、どの位置にあっても断る（仕様書 9 章の「送らない」）
  if (origin.includes(WILDCARD)) {
    throw new Error(`宛先 ${name} の ${origin} は広い指定。* を使わず、住所を 1 つずつ書く`);
  }
  const url = new URL(origin);
  if (url.protocol !== "https:") {
    throw new Error(`宛先 ${name} の ${origin} は https の住所にする`);
  }
  if (url.origin !== origin) {
    throw new Error(`宛先 ${name} の ${origin} は住所だけを書く（道・問い・末尾の / を付けない）`);
  }
  return { name, origin };
}
