// 条件 5: 置き場の外の URL を読もうとすると、ブラウザが止める。
// 外への要求は page.route で数える。CSP が止めた要求は網に出ないので、route には 1 件も来ない。
// route は、CSP が効かなかったときに外へ出さないための安全網も兼ねる（止めた理由は違反の知らせで見分ける）。
// preview のサーバーは、meta と同じ CSP を応答のヘッダーでも送る（vite.config.ts、Issue #84）。2 つの決まりが同じ違反を 1 回ずつ
// 知らせるので、同じ知らせは 1 件に数える。
import { expect, test, type Page } from "@playwright/test";
import { loadDestinations } from "../../config/destinations.ts";
import { buildCsp } from "../../src/security/csp.ts";

const OUTSIDE_ORIGIN = "https://example.com";

interface Attempt {
  readonly fetchOutcome: string;
  readonly imageOutcome: string;
  readonly violations: readonly string[];
}

// ページの中で外の住所に fetch と画像の読み込みを 1 回ずつ試し、結果と CSP の違反の知らせ 2 種類を返す
function tryOutsideLoads(page: Page): Promise<Attempt> {
  return page.evaluate(async (outside): Promise<Attempt> => {
    const violations = new Set<string>();
    const twoViolations = new Promise<void>((resolve) => {
      document.addEventListener("securitypolicyviolation", (event) => {
        violations.add(`${event.effectiveDirective} ${event.blockedURI}`);
        if (violations.size === 2) resolve();
      });
    });
    const fetchOutcome = await fetch(`${outside}/data.json`).then(
      () => "読めた",
      () => "止まった",
    );
    const imageOutcome = await new Promise<string>((resolve) => {
      const image = new Image();
      image.onload = () => {
        resolve("読めた");
      };
      image.onerror = () => {
        resolve("止まった");
      };
      image.src = `${outside}/pixel.png`;
    });
    await twoViolations;
    return { fetchOutcome, imageOutcome, violations: [...violations] };
  }, OUTSIDE_ORIGIN);
}

test("外の URL への fetch と画像の読み込みを、CSP が止める", async ({ page, baseURL }) => {
  const origin = new URL(baseURL ?? "").origin;
  const outsideRequests: string[] = [];
  await page.route(
    (url) => url.origin !== origin,
    (route) => {
      outsideRequests.push(route.request().url());
      return route.abort();
    },
  );

  await page.goto("/");
  const policy = await page.locator('meta[http-equiv="Content-Security-Policy"]').getAttribute("content");
  expect(policy).toBe(buildCsp(loadDestinations()));

  expect(await tryOutsideLoads(page)).toEqual({
    fetchOutcome: "止まった",
    imageOutcome: "止まった",
    violations: [`connect-src ${OUTSIDE_ORIGIN}/data.json`, `img-src ${OUTSIDE_ORIGIN}/pixel.png`],
  });
  expect(outsideRequests).toEqual([]);
});
