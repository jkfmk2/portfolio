import { test, expect } from "../support/fixtures";

const success = {
  updated_at: "2026-12-13T12:00:00",
  prices: { added: 1, updated: 0, skipped: 0, total: 1, skipped_items: [] },
  fx_rates: { added: 1, updated: 0, skipped: 0, total: 1, skipped_items: [] },
  errors: [],
};

test("successful market update refreshes queries and enforces the 60-second cooldown", async ({ page }) => {
  await page.clock.install();
  let updates = 0;
  const reads: Record<string, number> = { prices: 0, "fx-rates": 0, "portfolio/summary": 0 };
  page.on("request", (request) => {
    const key = new URL(request.url()).pathname.replace("/api/", "");
    if (request.method() === "GET" && key in reads) reads[key]++;
  });
  await page.route("**/api/market/update", async (route) => {
    updates++;
    await route.fulfill({ json: success });
  });
  await page.goto("/settings");
  await expect.poll(() => Object.values(reads).every((count) => count >= 1)).toBe(true);
  const before = { ...reads };
  await page.getByRole("button", { name: "立即更新" }).click();
  await expect(page.getByText("價格：新增 1、更新 0、略過 0")).toBeVisible();
  await expect(page.getByRole("button", { name: /秒後可更新/ })).toBeDisabled();
  await expect.poll(() => Object.keys(reads).every((key) => reads[key] > before[key])).toBe(true);
  await page.clock.fastForward(61_000);
  await expect(page.getByRole("button", { name: "立即更新" })).toBeEnabled();
  expect(updates).toBe(1);
});

for (const format of ["seconds", "http-date"] as const) {
  test(`429 honors Retry-After (${format}) and permits a later manual retry`, async ({ page }) => {
    await page.clock.install();
    let updates = 0;
    await page.route("**/api/market/update", async (route) => {
      updates++;
      const now = await page.evaluate(() => Date.now());
      await route.fulfill(updates === 1 ? {
        status: 429, json: { error: "market_update_cooldown" },
        headers: { "Retry-After": format === "seconds" ? "5" : new Date(now + 5000).toUTCString() },
      } : { json: success });
    });
    await page.goto("/settings");
    await page.getByRole("button", { name: "立即更新" }).click();
    await expect(page.getByText("市場資料更新仍在冷卻中，請等待倒數結束。")).toBeVisible();
    await expect(page.getByRole("button", { name: /[1-5] 秒後可更新/ })).toBeDisabled();
    await page.clock.fastForward(6_000);
    await expect(page.getByRole("button", { name: "立即更新" })).toBeEnabled();
    expect(updates).toBe(1);
    await page.getByRole("button", { name: "立即更新" }).click();
    await expect(page.getByText("價格：新增 1、更新 0、略過 0")).toBeVisible();
    expect(updates).toBe(2);
  });
}

test("server failure retains fallback cooldown; an ordinary 4xx releases it", async ({ page }) => {
  await page.clock.install();
  let status = 503;
  let updates = 0;
  await page.route("**/api/market/update", async (route) => {
    updates++;
    await route.fulfill({ status, json: { error: status === 400 ? "invalid_date" : "unavailable" } });
  });
  await page.goto("/settings");
  await page.getByRole("button", { name: "立即更新" }).click();
  await expect(page.getByText("伺服器暫時無法處理請求，請稍後重試。")).toBeVisible();
  await expect(page.getByRole("button", { name: /秒後可更新/ })).toBeDisabled();
  await page.clock.fastForward(61_000);
  await expect(page.getByRole("button", { name: "立即更新" })).toBeEnabled();
  expect(updates).toBe(1);
  status = 400;
  await page.getByRole("button", { name: "立即更新" }).click();
  await expect(page.getByText("請填寫有效的 YYYY-MM-DD 日期，不可留空。")).toBeVisible();
  await expect(page.getByRole("button", { name: "立即更新" })).toBeEnabled();
  expect(updates).toBe(2);
});
