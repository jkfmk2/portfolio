import { test, expect } from "../support/fixtures";
import type { Instrument, TransactionList } from "../../src/lib/api";

test("zero-coupon bond: nominal input, percentage valuation, redemption and edit", async ({ page, request, seed }) => {
  await page.goto("/instruments");
  await page.getByRole("button", { name: "新增標的", exact: true }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("代號", { exact: true }).fill("912797XK8");
  await form.getByLabel("名稱", { exact: true }).fill("Treasury bill");
  await form.getByRole("combobox", { name: "類型", exact: true }).selectOption("bond");
  await form.getByRole("combobox", { name: "債券種類", exact: true }).selectOption("zero_coupon");
  await form.getByRole("combobox", { name: "幣別", exact: true }).selectOption("USD");
  await form.getByLabel("到期日", { exact: true }).fill("2024-03-30");
  await form.getByLabel("CUSIP", { exact: true }).fill("912797XK8");
  await form.getByRole("button", { name: "建立標的", exact: true }).click();
  await expect(form).toBeHidden();
  const instruments = await (await request.get("/api/instruments")).json() as Instrument[];
  const bond = instruments.find((i) => i.symbol === "912797XK8")!;
  expect(bond).toMatchObject({ face_value: 1000, coupon_rate: 0, quote_convention: "percent" });

  await page.goto("/transactions");
  await page.getByRole("button", { name: "新增交易", exact: true }).click();
  await form.getByLabel(/^標的/).selectOption(String(bond.id));
  await form.getByLabel(/^資金帳戶/).selectOption(String(seed.usd));
  await form.getByLabel("日期", { exact: true }).fill("2023-12-01");
  await form.getByLabel("交易總面額", { exact: true }).fill("10000");
  await form.getByLabel("成交報價（每 100 面額）", { exact: true }).fill("98.595139");
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form).toBeHidden();
  const row = page.getByRole("row").filter({ hasText: "912797XK8" });
  await row.getByRole("button", { name: "編輯", exact: true }).click();
  await expect(form.getByLabel("交易總面額", { exact: true })).toHaveValue("10000");
  expect(Number(await form.getByLabel("成交報價（每 100 面額）", { exact: true }).inputValue())).toBeCloseTo(98.595139, 6);
  await form.getByLabel("交易總面額", { exact: true }).fill("1001");
  await form.getByRole("button", { name: "儲存修改", exact: true }).click();
  await expect(form).toBeHidden();
  await row.getByRole("button", { name: "編輯", exact: true }).click();
  await expect(form.getByLabel("交易總面額", { exact: true })).toHaveValue("1001");
  await form.getByLabel("交易總面額", { exact: true }).fill("10000");
  await form.getByRole("button", { name: "儲存修改", exact: true }).click();
  await expect(form).toBeHidden();

  await page.goto("/settings");
  await page.getByRole("combobox", { name: "標的", exact: true }).selectOption(String(bond.id));
  await page.getByLabel("評估報價（每 100 面額）", { exact: true }).fill("98.774583");
  const priceResponse = page.waitForResponse((r) => r.url().endsWith("/api/prices") && r.request().method() === "POST");
  await page.getByRole("button", { name: "儲存", exact: true }).last().click();
  expect((await (await priceResponse).json()).close).toBeCloseTo(987.74583, 6);

  await page.goto("/");
  await expect(page.getByText("已到期，待兌付", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "登錄兌付", exact: true }).click();
  await expect(form.getByLabel("交易總面額", { exact: true })).toHaveValue("10000");
  await expect(form.getByLabel("成交報價（每 100 面額）", { exact: true })).toHaveValue("100");
  await form.getByLabel(/^資金帳戶/).selectOption(String(seed.usd));
  await form.getByRole("button", { name: "新增交易", exact: true }).click();
  await expect(form).toBeHidden();
  await expect(page.getByText("已到期，待兌付", { exact: true })).toBeHidden();
  const ledger = await (await request.get("/api/transactions")).json() as TransactionList;
  expect(ledger.items.find((t) => t.type === "redeem")).toMatchObject({
    quantity: 10, price: 1000, gross_amount: 10000, cash_account_id: seed.usd,
  });
});
