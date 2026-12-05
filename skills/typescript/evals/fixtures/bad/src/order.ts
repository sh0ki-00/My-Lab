// 負例: 決まりごとに 1 か所ずつ破った注文の処理。evals/run.sh が、決まりの名前で落ちることを確かめる。
type Status = { kind: "open" } | { kind: "paid"; paidAt: string } | { kind: "cancelled" };

export function label(status: Status): string {
  switch (status.kind) {
    case "open":
      return "未払い";
    case "paid":
      return "支払い済み";
    default:
      return "取り消し";
  }
}

export function parse(body: string): any {
  return JSON.parse(body);
}

// @ts-ignore
export const count: number = "3";

// @ts-expect-error
export const total: number = "4";

export const raw = JSON.parse("{}") as { id: number };

export function first(rows: ReadonlyMap<string, number>): number {
  return rows.get("a")!;
}

export const same = (a: number, b: number): boolean => a == b;

var retries = 0;
export { retries };
