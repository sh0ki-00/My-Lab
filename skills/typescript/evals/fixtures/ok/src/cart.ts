// notes.ts が別名で読み込む相手。
export type Cart = { readonly totalYen: number };

export function payableYen(cart: Cart): number {
  return cart.totalYen;
}
