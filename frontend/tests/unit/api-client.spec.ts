import { test, expect } from "@playwright/test";
import { ApiError, parseRetryAfter, shouldRetryQuery } from "../../src/lib/api-error";
import { createTransaction, deleteTransaction, listAccounts, updateMarketData } from "../../src/lib/api";

const originalFetch = globalThis.fetch;
test.afterEach(() => { globalThis.fetch = originalFetch; });

test("API preserves status, code, validation details and Retry-After", async () => {
  const details = [{ loc: ["quantity"], type: "greater_than", msg: "Must be positive", input: -1 }];
  globalThis.fetch = async () => new Response(JSON.stringify({ error: "validation_error", details }), {
    status: 400, headers: { "Retry-After": "7", "Content-Type": "application/json" },
  });
  const error = await createTransaction({ quantity: -1 }).catch((value: unknown) => value);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 400, code: "validation_error", details, retryAfter: 7 });
  expect((error as Error).message).toContain("數量");
});

test("Chinese business errors display explanations without exposing input values", () => {
  const error = new ApiError(400, "validation_error", [{
    type: "value_error", msg: "Value error, 買賣金額須至少為 0.0001",
    loc: [], input: { note: "private investment note" },
  }]);
  expect(error.message).toBe("買賣金額須至少為 0.0001");
  expect(error.message).not.toContain("private investment note");
  for (const details of [null, {}, [null], [{ msg: 123 }]]) {
    expect(new ApiError(400, "validation_error", details).message).toBe("輸入資料不正確，請檢查欄位內容。");
  }
});

test("requests send the required header and JSON body; DELETE handles 204", async () => {
  const requests: { url: string; init?: RequestInit }[] = [];
  globalThis.fetch = async (url, init) => {
    requests.push({ url: String(url), init });
    return init?.method === "DELETE" ? new Response(null, { status: 204 })
      : new Response(JSON.stringify({ id: 1 }), { status: 201 });
  };
  const body = { account_id: 1, type: "deposit", gross_amount: 100 };
  await expect(createTransaction(body)).resolves.toEqual({ id: 1 });
  expect(requests[0].url).toBe("/api/transactions");
  expect(new Headers(requests[0].init?.headers).get("X-Portfolio-Request")).toBe("1");
  expect(new Headers(requests[0].init?.headers).get("Content-Type")).toBe("application/json");
  expect(JSON.parse(requests[0].init!.body as string)).toEqual(body);
  await expect(deleteTransaction(1)).resolves.toBeUndefined();
});

for (const status of [400, 413, 429, 503]) {
  test(`HTTP ${status} with a non-JSON response remains a typed error`, async () => {
    globalThis.fetch = async () => new Response("<html>upstream error</html>", { status });
    const error = await listAccounts().catch((value: unknown) => value);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status, code: undefined, details: undefined });
    expect((error as Error).message).not.toContain("<html>");
  });
}

test("cooldown error retains seconds and has a Chinese explanation", async () => {
  globalThis.fetch = async () => new Response(JSON.stringify({ error: "market_update_cooldown" }), {
    status: 429, headers: { "Retry-After": "12" },
  });
  const error = await updateMarketData().catch((value: unknown) => value);
  expect(error).toMatchObject({ status: 429, code: "market_update_cooldown", retryAfter: 12 });
  expect((error as Error).message).toContain("冷卻");
});

test("network errors receive a connection message, but aborts remain aborts", async () => {
  globalThis.fetch = async () => { throw new TypeError("Failed to fetch"); };
  await expect(listAccounts()).rejects.toThrow("無法連線至伺服器");
  const abort = new DOMException("Cancelled", "AbortError");
  globalThis.fetch = async () => { throw abort; };
  await expect(listAccounts()).rejects.toBe(abort);
});

test("Retry-After parses seconds, HTTP dates, zero and expired dates", () => {
  const now = Date.parse("2026-12-13T12:00:00Z");
  for (const [value, expected] of [
    ["15", 15], [" 15 ", 15], ["0", 0],
    ["Sun, 13 Dec 2026 12:00:10 GMT", 10], ["Sun, 13 Dec 2026 11:59:00 GMT", 0],
    ["invalid", undefined], ["", undefined], [null, undefined],
  ] as const) {
    expect(parseRetryAfter(value, now), String(value)).toBe(expected);
  }
});

test("query retry policy never retries 4xx and permits one retry for other failures", () => {
  for (const status of [400, 401, 403, 404, 422, 429]) {
    expect(shouldRetryQuery(0, new ApiError(status))).toBe(false);
  }
  for (const error of [new ApiError(500), new ApiError(503), new Error("offline")]) {
    expect(shouldRetryQuery(0, error)).toBe(true);
    expect(shouldRetryQuery(1, error)).toBe(false);
    expect(shouldRetryQuery(2, error)).toBe(false);
  }
});
