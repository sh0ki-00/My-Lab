// 条件 2 と 3: 画面の見本の試験。見本の計算を Web Worker で 3 秒回す間も、画面のボタンが押せる。
// 押した数が 3 になった時点で状態がまだ「計算中」なら、3 回の押しは計算の途中に処理されたと言える。
// 計算が画面と同じ流れにあれば、押しは計算の終わりまで処理されず、状態は先に「終わりました」になる。
import { expect, test } from "@playwright/test";

const SAMPLE_SECONDS = 3;

test("見本の計算を Web Worker で 3 秒回す間も、ボタンが押せる", async ({ page }) => {
  await page.goto("/");
  const status = page.getByRole("status");
  const press = page.getByRole("button", { name: "押した数を数える" });

  await page.getByRole("button", { name: "見本の計算を始める" }).click();
  await expect(status).toContainText("計算中です。");

  await press.click();
  await press.click();
  await press.click();
  await expect(page.getByText("押した数: 3")).toBeVisible();
  await expect(status).toContainText("計算中です。");

  await expect(status).toContainText("計算が終わりました。", { timeout: 15_000 });
  const finished = (await status.textContent()) ?? "";
  const seconds = Number(/(\d+\.\d) 秒/.exec(finished)?.[1]);
  expect(seconds).toBeGreaterThanOrEqual(SAMPLE_SECONDS);
});
