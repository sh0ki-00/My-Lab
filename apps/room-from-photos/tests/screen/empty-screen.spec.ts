// 条件 1（dev の組）と条件 6 の Chromium の分（preview の組）: 空の画面が開く。
// 空の画面は、見出し・部屋が無いことの知らせ・three.js が WebGL2 で描いた空の立体の枠の 3 つ。
import { expect, test } from "@playwright/test";

test("空の画面が Chromium で開き、エラーを出さない", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => consoleErrors.push(error.message));

  await page.goto("/");

  await expect(page.getByRole("heading", { level: 1, name: "写真から部屋を組み立てる" })).toBeVisible();
  await expect(page.getByText("部屋はまだありません。")).toBeVisible();
  await expect(page.getByRole("img", { name: "部屋の立体（まだ空です）" })).toHaveAttribute("data-scene", "drawn");
  expect(consoleErrors).toEqual([]);
});
