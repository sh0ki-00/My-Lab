// 完成例: 会員の割引を引いた支払い額。直す前のコードと検査の出力は code-check-example.md にある。
// 商品の明細の型は、カートの外でも使うので 1 か所にだけ置く（DRY）。
export type Item = { readonly sku: string; readonly priceYen: number };

// 割引の率は営業の決めで変わるので、名前を付けて 1 か所に置く。
const MEMBER_DISCOUNT_RATE = 0.1;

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
      // 新しい客の種類を足して case を忘れたら、型の検査がここで止める（表明）。
      const unreachable: never = cart;
      return unreachable;
    }
  }
}
