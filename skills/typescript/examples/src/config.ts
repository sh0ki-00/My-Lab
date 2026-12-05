// 設定の値は satisfies で型を確かめ、値の細かい型（"order" などの鍵）を残す。
type ApiPlan = {
  readonly timeoutMs: number;
  readonly retries: number;
};

export const API_PLANS = {
  order: { timeoutMs: 3000, retries: 2 },
  report: { timeoutMs: 10000, retries: 0 },
} as const satisfies Readonly<Record<string, ApiPlan>>;

export type ApiName = keyof typeof API_PLANS;

export function timeoutOf(name: ApiName): number {
  return API_PLANS[name].timeoutMs;
}
