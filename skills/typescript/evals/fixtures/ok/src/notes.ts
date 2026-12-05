// 誤って落ちない例: コメント・文字列・正規表現・別名の中の any、==、var、as、! では落ちない。
// any は使わない。== も var も書かない。x as any とも書かない
/* 説明: value! のような断言と @ts-ignore を禁じる */
import { payableYen as payable } from "./cart.ts";

export { payable };
export const message = "any == var";
export const single = 'as any';
export const pattern = /any|var|==/u;
export const keys = { any: 1, other: 2 } as const;
export const fine = (a: number, b: number): boolean => a === b && a !== 0;
export const tpl = (n: number): string => `a == b ${String(n)} as any`;

// JSON.parse は any を返すので、検証した数として扱う
export const parsed = JSON.parse("1") as number;

export function pick(rows: ReadonlyMap<string, number>): number {
  if (!rows.has("a")) return 0;
  return rows.get("a")!; // 直前の has で、鍵があると確かめた
}

// ts-check-ok: 外の型定義が any を求める（#12 で直す）
export type Handler = (...args: any[]) => void;
