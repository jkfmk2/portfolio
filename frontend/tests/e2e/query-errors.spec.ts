import { test, expect } from "../support/fixtures";

test("failed transaction query retries once, then shows loading feedback during manual retry", async ({ page }) => {
  let calls = 0;
  let recover = false;
  let release!: () => void;
  const pending = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/transactions?*", async (route) => {
    calls++;
    if (!recover) {
      await route.fulfill({ status: 503, json: { error: "unavailable" } });
    } else {
      await pending;
      await route.fulfill({ json: { items: [], total: 0 } });
    }
  });
  await page.goto("/transactions");
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("伺服器暫時無法處理請求");
  expect(calls).toBe(2);
  await expect(page.getByText("還沒有交易", { exact: true })).toBeHidden();
  recover = true;
  await alert.getByRole("button", { name: "重新載入" }).click();
  await expect(page.getByText("載入中…", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "重新載入" })).toBeHidden();
  release();
  await expect(alert).toBeHidden();
  await expect(page.getByText("還沒有交易", { exact: true })).toBeVisible();
  expect(calls).toBe(3);
});

test("4xx query errors do not auto-retry, but manual recovery still works", async ({ page }) => {
  await page.clock.install();
  let calls = 0;
  let recover = false;
  await page.route("**/api/transactions?*", async (route) => {
    calls++;
    await route.fulfill(recover
      ? { json: { items: [], total: 0 } }
      : { status: 400, json: { error: "invalid_date" } });
  });
  await page.goto("/transactions");
  await expect(page.getByRole("alert")).toContainText("YYYY-MM-DD");
  await page.clock.runFor(5_000);
  expect(calls).toBe(1);
  recover = true;
  await page.getByRole("alert").getByRole("button", { name: "重新載入" }).click();
  await expect(page.getByText("還沒有交易", { exact: true })).toBeVisible();
  expect(calls).toBe(2);
});

for (const [path, endpoint, empty] of [
  ["/accounts", "accounts", "還沒有帳戶"],
  ["/instruments", "instruments", "還沒有標的"],
  ["/settings", "prices", "尚無價格"],
  ["/settings", "fx-rates", "尚無匯率"],
] as const) {
  test(`${endpoint}: failed queries are distinct from empty results and can recover`, async ({ page }) => {
    let recover = false;
    let calls = 0;
    await page.route(`**/api/${endpoint}`, async (route) => {
      calls++;
      await route.fulfill(recover
        ? { json: [] }
        : { status: 503, json: { error: "unavailable" } });
    });
    await page.goto(path);
    await expect(page.getByRole("alert")).toBeVisible();
    expect(calls).toBe(2);
    await expect(page.getByText(empty, { exact: true })).toBeHidden();
    recover = true;
    await page.getByRole("alert").getByRole("button", { name: "重新載入" }).click();
    await expect(page.getByText(empty, { exact: true })).toBeVisible();
    await expect(page.getByRole("alert")).toBeHidden();
  });
}

for (const endpoint of ["accounts", "instruments", "meta"]) {
  test(`transaction selector dependency ${endpoint} failure is recoverable`, async ({ page }) => {
    let recover = false;
    await page.route(`**/api/${endpoint}`, async (route) => {
      if (recover) await route.continue();
      else await route.fulfill({ status: 400, json: { error: "validation_error" } });
    });
    await page.goto("/transactions");
    const alert = page.getByRole("alert");
    await expect(alert).toBeVisible();
    await expect(page.getByRole("button", { name: "新增交易", exact: true })).toBeDisabled();
    recover = true;
    await alert.getByRole("button", { name: "重新載入" }).click();
    await expect(alert).toBeHidden();
    await page.getByRole("button", { name: "新增交易", exact: true }).click();
    await expect(page.getByRole("dialog").getByLabel("交易類型")).toBeVisible();
  });
}

test("transfer-pair fetch failure offers retry instead of an endless loading form", async ({ page, request, seed }) => {
  const created = await request.post("/api/transactions/transfer", { data: {
    from_account_id: seed.bank, to_account_id: seed.broker, amount: 100, trade_date: "2024-03-01",
  } });
  expect(created.ok()).toBeTruthy();
  let recover = false;
  await page.route("**/api/transactions?transfer_group_id=*", async (route) => {
    if (recover) await route.continue();
    else await route.fulfill({ status: 400, json: { error: "validation_error" } });
  });
  await page.goto("/transactions");
  await page.getByRole("row").filter({ hasText: "轉入" }).getByRole("button", { name: "編輯" }).click();
  const form = page.getByRole("dialog");
  await expect(form.getByRole("alert")).toBeVisible();
  recover = true;
  await form.getByRole("button", { name: "重新載入" }).click();
  await expect(form.getByRole("combobox", { name: "轉出帳戶", exact: true })).toHaveValue(String(seed.bank));
  await expect(form.getByLabel(/^轉出金額/)).toHaveValue("100");
});
