import { test, expect } from "../support/fixtures";
import type { PortfolioSummary, TransactionList } from "../../src/lib/api";

test("account ledger creates, edits and deletes transactions from either account role", async ({ page, request, seed }) => {
  await page.goto(`/accounts/${seed.bank}`);
  const ledger = page.getByRole("region", { name: "相關交易" });
  const form = page.getByRole("dialog");
  await expect(ledger.getByText("尚無相關交易")).toBeVisible();
  await ledger.getByRole("button", { name: "新增交易" }).click();
  await expect(form.getByRole("combobox", { name: "證券帳戶", exact: true })).toHaveValue(String(seed.bank));
  await form.getByRole("combobox", { name: "證券帳戶", exact: true }).selectOption(String(seed.broker));
  await form.getByLabel(/^資金帳戶/).selectOption(String(seed.bank));
  await form.getByLabel(/^標的/).selectOption(String(seed.instrument));
  await form.getByLabel("日期", { exact: true }).fill("2024-02-01");
  await form.getByLabel("數量", { exact: true }).fill("2");
  await form.getByLabel("成交單價").fill("100");
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form).toBeHidden();
  const row = ledger.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) });
  await expect(row).toContainText("Test Broker");
  await expect(row).toContainText("資金：Test Bank");
  await expect(row).toContainText("-NT$200.00");
  await row.getByRole("button", { name: "編輯" }).click();
  await expect(form.getByRole("combobox", { name: "證券帳戶", exact: true })).toHaveValue(String(seed.broker));
  await expect(form.getByLabel(/^資金帳戶/)).toHaveValue(String(seed.bank));
  await form.getByLabel("數量", { exact: true }).fill("3");
  await form.getByRole("button", { name: "儲存修改" }).click();
  await expect(form).toBeHidden();
  await expect(row).toContainText("-NT$300.00");
  const summary = await (await request.get(`/api/portfolio/summary?account_id=${seed.bank}`)).json() as PortfolioSummary;
  expect(summary.cash_positions[0].amount).toBe(-300);

  await page.goto(`/accounts/${seed.broker}`);
  await expect(row).toContainText("-NT$300.00");
  page.once("dialog", (dialog) => void dialog.accept());
  await row.getByRole("button", { name: "刪除" }).click();
  await expect(ledger.getByText("尚無相關交易")).toBeVisible();
  expect((await (await request.get("/api/transactions")).json() as TransactionList).total).toBe(0);
  await expect(page.getByText("此帳戶尚無持倉")).toBeVisible();
});

for (const crossCurrency of [false, true]) {
  test(`account ledger ${crossCurrency ? "cross" : "same"}-currency transfer preserves paired legs`, async ({ page, request, seed }) => {
    const target = crossCurrency ? seed.usd : seed.broker;
    await page.goto(`/accounts/${seed.bank}`);
    const ledger = page.getByRole("region", { name: "相關交易" });
    const form = page.getByRole("dialog");
    await ledger.getByRole("button", { name: "轉帳", exact: true }).click();
    await expect(form.getByRole("combobox", { name: "轉出帳戶", exact: true })).toHaveValue(String(seed.bank));
    await expect(form.getByLabel(/^轉入帳戶/)).not.toHaveValue(String(seed.bank));
    await form.getByLabel(/^轉入帳戶/).selectOption(String(target));
    await form.getByLabel(/^轉出金額/).fill("3000");
    if (crossCurrency) await form.getByLabel(/^轉入金額/).fill("100");
    await form.getByLabel("日期", { exact: true }).fill("2024-03-01");
    await form.getByRole("button", { name: "建立轉帳" }).click();
    await expect(form).toBeHidden();
    await expect(ledger.getByRole("row").filter({ hasText: "轉出" })).toHaveCount(1);
    await expect(ledger.getByRole("row").filter({ hasText: "轉入" })).toHaveCount(0);

    await page.goto(`/accounts/${target}`);
    const incoming = ledger.getByRole("row").filter({ hasText: "轉入" });
    await incoming.getByRole("button", { name: "編輯" }).click();
    await expect(form.getByRole("combobox", { name: "轉出帳戶", exact: true })).toHaveValue(String(seed.bank));
    await expect(form.getByLabel(/^轉入帳戶/)).toHaveValue(String(target));
    await form.getByLabel(/^轉出金額/).fill("1500");
    if (crossCurrency) await form.getByLabel(/^轉入金額/).fill("50");
    await form.getByRole("button", { name: "儲存修改" }).click();
    await expect(form).toBeHidden();
    const before = await (await request.get("/api/transactions")).json() as TransactionList;
    expect(before.total).toBe(2);
    expect(before.items.find((t) => t.type === "transfer_out")?.gross_amount).toBe(1500);
    expect(before.items.find((t) => t.type === "transfer_in")?.gross_amount).toBe(crossCurrency ? 50 : 1500);
    page.once("dialog", (dialog) => void dialog.accept());
    await incoming.getByRole("button", { name: "刪除" }).click();
    await expect(ledger.getByText("尚無相關交易")).toBeVisible();
    expect((await (await request.get("/api/transactions")).json() as TransactionList).total).toBe(0);
  });
}

test("account ledger combines server filters, paginates and recovers after deleting the final page", async ({ page, request, seed }) => {
  for (let i = 0; i < 50; i++) {
    const result = await request.post("/api/transactions", { data: {
      account_id: seed.bank, type: "deposit", trade_date: "2024-02-01", gross_amount: 100, currency: "TWD",
    } });
    expect(result.ok()).toBeTruthy();
  }
  const buy = await request.post("/api/transactions", { data: {
    account_id: seed.broker, cash_account_id: seed.bank, instrument_id: seed.instrument,
    type: "buy", trade_date: "2024-01-01", quantity: 1, price: 100, currency: "TWD",
  } });
  expect(buy.ok()).toBeTruthy();
  const outside = await request.post("/api/transactions", { data: {
    account_id: seed.usd, type: "deposit", trade_date: "2024-02-01", gross_amount: 100, currency: "USD",
  } });
  expect(outside.ok()).toBeTruthy();

  await page.goto(`/accounts/${seed.bank}`);
  const ledger = page.getByRole("region", { name: "相關交易" });
  await expect(ledger.getByText("第 1 / 2 頁 · 共 51 筆")).toBeVisible();
  await expect(ledger.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) })).toHaveCount(0);
  await ledger.getByRole("button", { name: "下一頁" }).click();
  await expect(ledger.getByText("第 2 / 2 頁 · 共 51 筆")).toBeVisible();
  await expect(ledger.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) })).toHaveCount(1);
  await ledger.getByLabel("篩選交易類型").selectOption("buy");
  await ledger.getByLabel("篩選標的").selectOption(String(seed.instrument));
  await ledger.getByLabel("開始日期").fill("2024-01-01");
  await ledger.getByLabel("結束日期").fill("2024-01-01");
  await expect(ledger.getByText("第 1 / 1 頁 · 共 1 筆")).toBeVisible();
  await expect(ledger.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) })).toHaveCount(1);
  await ledger.getByLabel("開始日期").fill("2024-02-01");
  await expect(ledger.getByText("開始日期不可晚於結束日期。")).toBeVisible();
  await ledger.getByLabel("結束日期").fill("2024-02-01");
  await expect(ledger.getByText("沒有符合條件的交易")).toBeVisible();
  await ledger.getByRole("button", { name: "清除篩選" }).click();
  await expect(ledger.getByText("第 1 / 2 頁 · 共 51 筆")).toBeVisible();
  await ledger.getByRole("button", { name: "下一頁" }).click();
  await expect(ledger.getByText("第 2 / 2 頁 · 共 51 筆")).toBeVisible();
  page.once("dialog", (dialog) => void dialog.accept());
  await ledger.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) }).getByRole("button", { name: "刪除" }).click();
  await expect(ledger.getByText("第 1 / 1 頁 · 共 50 筆")).toBeVisible();
  await expect(ledger.getByRole("button", { name: "下一頁" })).toBeDisabled();
});
