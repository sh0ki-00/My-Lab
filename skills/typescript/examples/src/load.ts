// Promise を投げっぱなしにしない。await するか、catch で受ける。
import { timeoutOf } from "./config.ts";
import { parseCart, type ParseResult } from "./parse.ts";

export async function loadCart(url: string): Promise<ParseResult> {
  const response = await fetch(url, { signal: AbortSignal.timeout(timeoutOf("order")) });
  if (!response.ok) return { ok: false, reason: `HTTP ${String(response.status)}` };
  const body: unknown = await response.json();
  return parseCart(body);
}

export function prefetchCart(url: string, onError: (error: unknown) => void): void {
  loadCart(url).catch(onError);
}
