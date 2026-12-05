// カートの支払額。会員かどうかを判別できるユニオンで分け、足し忘れを never で止める。
export const MEMBER_DISCOUNT_RATE = 0.1;

export type Item = {
  readonly name: string;
  readonly priceYen: number;
  readonly qty: number;
};

export type Cart =
  | { kind: "guest"; items: readonly Item[]; totalYen: number }
  | { kind: "member"; items: readonly Item[]; totalYen: number };

export function payableYen(cart: Cart): number {
  if (cart.items.length === 0) return 0;
  switch (cart.kind) {
    case "guest":
      return cart.totalYen;
    case "member":
      return cart.totalYen * (1 - MEMBER_DISCOUNT_RATE);
    default: {
      const unreachable: never = cart;
      return unreachable;
    }
  }
}
