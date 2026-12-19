import { test, expect } from "../support/fixtures";
import type { Instrument } from "../../src/lib/api";

test("stock asset class defaults to stock and can be overridden", async ({ page, request, seed }) => {
  await page.goto("/instruments");
  const form = page.getByRole("dialog");
  const assetClass = form.getByRole("combobox", { name: /^資產屬性/ });
  const existing = page.getByRole("row").filter({ has: page.getByText("TEST", { exact: true }) });
  await existing.getByRole("button", { name: "編輯" }).click();
  await expect(assetClass).toHaveValue("stock");
  await form.getByRole("button", { name: "取消" }).click();

  await page.getByRole("button", { name: "新增標的" }).click();
  await expect(assetClass).toHaveValue("stock");
  await expect(form.getByRole("combobox", { name: /^地區/ })).toBeVisible();
  await form.getByLabel("代號", { exact: true }).fill("CLASS");
  await form.getByLabel("名稱", { exact: true }).fill("Class test");
  await assetClass.selectOption("bond");
  await expect(form.getByRole("combobox", { name: /^地區/ })).toBeHidden();
  await form.getByRole("button", { name: "建立標的" }).click();
  await expect(form).toBeHidden();

  const instruments = await (await request.get("/api/instruments")).json() as Instrument[];
  const stock = instruments.find((i) => i.symbol === "CLASS")!;
  expect(stock).toMatchObject({ asset_type: "stock", asset_class: "bond", asset_class_label: "債券", region: null });
  expect(instruments.find((i) => i.id === seed.instrument)?.asset_class_label).toBe("股票");
  const row = page.getByRole("row").filter({ has: page.getByText("CLASS", { exact: true }) });
  await expect(row.getByText("債券", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "編輯" }).click();
  await expect(assetClass).toHaveValue("bond");
  await assetClass.selectOption("stock");
  await expect(form.getByRole("combobox", { name: /^地區/ })).toBeVisible();
  await form.getByRole("button", { name: "儲存修改" }).click();
  await expect(form).toBeHidden();
  const updated = await (await request.get(`/api/instruments/${stock.id}`)).json() as Instrument;
  expect(updated).toMatchObject({ asset_type: "stock", asset_class: "stock", asset_class_label: "股票" });
});
