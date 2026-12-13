import { test, expect } from "../support/fixtures";
import type { TransactionList, PortfolioSummary } from "../../src/lib/api";

test("create and edit a funded trade, including negative fee/tax adjustments", async ({ page, request, seed }) => {
  await page.goto("/transactions");
  await expect(page.getByText("還沒有交易", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "新增交易", exact: true }).click();
  const form = page.getByRole("dialog");
  await form.getByRole("combobox", { name: "證券帳戶", exact: true }).selectOption(String(seed.broker));
  await form.getByLabel(/^資金帳戶/).selectOption(String(seed.bank));
  await form.getByLabel(/^標的/).selectOption(String(seed.instrument));
  await form.getByLabel("日期", { exact: true }).fill("2024-02-29");
  await form.getByLabel("數量", { exact: true }).fill("10");
  await form.getByLabel("成交單價").fill("100");
  await form.getByLabel(/^手續費/).fill("-5");
  await form.getByLabel(/^稅費/).fill("-1");
  await form.getByLabel("備註").fill("Created in browser");
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form).toBeHidden();
  const row = page.getByRole("row").filter({ hasText: "TEST" });
  await expect(row).toContainText("-NT$994.00");
  let ledger = await (await request.get("/api/transactions")).json() as TransactionList;
  expect(ledger.total).toBe(1);
  expect(ledger.items[0]).toMatchObject({
    account_id: seed.broker, cash_account_id: seed.bank, instrument_id: seed.instrument,
    quantity: 10, gross_amount: 1000, fee: -5, tax: -1, cash_flow: -994,
    note: "Created in browser",
  });
  const id = ledger.items[0].id;
  await row.getByRole("button", { name: "編輯", exact: true }).click();
  await expect(form.getByLabel("數量", { exact: true })).toHaveValue("10");
  await form.getByLabel("數量", { exact: true }).fill("20");
  await form.getByLabel("成交單價").fill("90");
  await form.getByLabel(/^手續費/).fill("10");
  await form.getByLabel(/^稅費/).fill("0");
  await form.getByRole("button", { name: "儲存修改" }).click();
  await expect(form).toBeHidden();
  await expect(row).toContainText("NT$1,800.00");
  await expect(row).toContainText("-NT$1,810.00");
  ledger = await (await request.get("/api/transactions")).json() as TransactionList;
  expect(ledger.total).toBe(1);
  expect(ledger.items[0]).toMatchObject({ id, quantity: 20, gross_amount: 1800, fee: 10, tax: 0 });
  const summary = await (await request.get("/api/portfolio/summary")).json() as PortfolioSummary;
  expect(summary.holdings[0]).toMatchObject({ quantity: 20, avg_cost: 90.5 });
  expect(summary.cash_positions.find((cash) => cash.account_id === seed.bank)?.amount).toBe(-1810);
  await page.reload();
  await expect(row).toContainText("-NT$1,810.00");
});

test("invalid trade stays open with its inputs intact and can be corrected", async ({ page, request, seed }) => {
  await page.goto("/transactions");
  await page.getByRole("button", { name: "新增交易", exact: true }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel(/^標的/).selectOption(String(seed.instrument));
  await form.getByLabel("數量", { exact: true }).fill("0");
  await form.getByLabel("成交單價").fill("100");
  await form.getByLabel("備註").fill("Keep my input");
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form.getByText("買賣數量與成交單價須至少為 0.000001", { exact: true })).toBeVisible();
  await expect(form.getByLabel("備註")).toHaveValue("Keep my input");
  expect((await (await request.get("/api/transactions")).json() as TransactionList).total).toBe(0);
  await form.getByLabel("數量", { exact: true }).fill("1");
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form).toBeHidden();
  await expect(page.getByRole("row").filter({ hasText: "TEST" })).toBeVisible();
});

for (const crossCurrency of [false, true]) {
  test(`${crossCurrency ? "cross" : "same"}-currency transfer creates, edits and deletes both legs`, async ({ page, request, seed }) => {
    await page.goto("/transactions");
    await page.getByRole("button", { name: "轉帳", exact: true }).click();
    const form = page.getByRole("dialog");
    await form.getByRole("combobox", { name: "轉出帳戶", exact: true }).selectOption(String(seed.bank));
    await form.getByLabel(/^轉入帳戶/).selectOption(String(crossCurrency ? seed.usd : seed.broker));
    await form.getByLabel(/^轉出金額/).fill("30000");
    if (crossCurrency) await form.getByLabel(/^轉入金額/).fill("1000");
    await form.getByLabel("日期", { exact: true }).fill("2024-03-01");
    await form.getByRole("textbox", { name: "備註", exact: true }).fill("Transfer original");
    await form.getByRole("button", { name: "建立轉帳" }).click();
    await expect(form).toBeHidden();
    await expect(page.getByRole("row").filter({ hasText: "轉入" })).toHaveCount(1);
    await expect(page.getByRole("row").filter({ hasText: "轉出" })).toHaveCount(1);
    const before = await (await request.get("/api/transactions")).json() as TransactionList;
    expect(before.total).toBe(2);
    const group = before.items[0].transfer_group_id;
    expect(group).toBeTruthy();
    expect(before.items.every((item) => item.transfer_group_id === group)).toBe(true);

    // Open from the incoming leg; the form must still load both sides correctly.
    await page.getByRole("row").filter({ hasText: "轉入" }).getByRole("button", { name: "編輯" }).click();
    await expect(form.getByLabel("交易類型")).toBeDisabled();
    await expect(form.getByRole("combobox", { name: "轉出帳戶", exact: true })).toHaveValue(String(seed.bank));
    await form.getByLabel(/^轉出金額/).fill("15000");
    if (crossCurrency) await form.getByLabel(/^轉入金額/).fill("500");
    await form.getByLabel("日期", { exact: true }).fill("2024-03-05");
    await form.getByRole("textbox", { name: "備註", exact: true }).fill("Transfer edited");
    await form.getByRole("button", { name: "儲存修改" }).click();
    await expect(form).toBeHidden();
    await expect(page.getByRole("row").filter({ hasText: "轉出" })).toContainText("NT$15,000.00");
    const after = await (await request.get(`/api/transactions?transfer_group_id=${group}`)).json() as TransactionList;
    expect(after.total).toBe(2);
    expect(after.items.map((item) => item.id).sort()).toEqual(before.items.map((item) => item.id).sort());
    for (const item of after.items) {
      expect(item).toMatchObject({ trade_date: "2024-03-05", note: "Transfer edited", transfer_group_id: group });
    }
    expect(after.items.find((item) => item.type === "transfer_out")?.gross_amount).toBe(15000);
    expect(after.items.find((item) => item.type === "transfer_in")?.gross_amount).toBe(crossCurrency ? 500 : 15000);

    page.once("dialog", (dialog) => { void dialog.accept(); });
    await page.getByRole("row").filter({ hasText: "轉入" }).getByRole("button", { name: "刪除" }).click();
    await expect(page.getByText("還沒有交易", { exact: true })).toBeVisible();
    expect((await (await request.get("/api/transactions")).json() as TransactionList).total).toBe(0);
  });
}
