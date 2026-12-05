// 外から来た値を unknown で受け、形を確かめてから Cart にする。any と as を使わない。
import type { Cart, Item } from "./cart.ts";

export type ParseResult =
  | { ok: true; cart: Cart }
  | { ok: false; reason: string };

function isRecord(value: unknown): value is Readonly<Record<string, unknown>> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function toItem(value: unknown): Item | undefined {
  if (!isRecord(value)) return undefined;
  const { name, priceYen, qty } = value;
  if (typeof name !== "string") return undefined;
  if (typeof priceYen !== "number" || typeof qty !== "number") return undefined;
  return { name, priceYen, qty };
}

export function parseCart(input: unknown): ParseResult {
  if (!isRecord(input)) return { ok: false, reason: "オブジェクトでない" };
  const { kind, items } = input;
  if (kind !== "guest" && kind !== "member") {
    return { ok: false, reason: "kind が guest でも member でもない" };
  }
  if (!Array.isArray(items)) return { ok: false, reason: "items が配列でない" };
  const list: readonly unknown[] = items;
  const parsed: Item[] = [];
  for (const raw of list) {
    const item = toItem(raw);
    if (item === undefined) return { ok: false, reason: "items に形の違う要素がある" };
    parsed.push(item);
  }
  const totalYen = parsed.reduce((sum, item) => sum + item.priceYen * item.qty, 0);
  return { ok: true, cart: { kind, items: parsed, totalYen } };
}
