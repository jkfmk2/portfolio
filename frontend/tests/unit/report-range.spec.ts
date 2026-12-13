import { test, expect } from "@playwright/test";
import { netWorthPresetRange, presetRange, reportRangeError } from "../../src/lib/report-range";

test("custom dates remain empty instead of silently selecting today or all history", () => {
  expect(presetRange("custom", "", "")).toEqual({ from: "", to: "" });
  expect(netWorthPresetRange("custom", "", "")).toEqual({ from: "", to: "" });
  expect(reportRangeError({ from: "", to: "2024-02-29" })).toContain("有效");
  expect(reportRangeError({ from: "2024-02-29", to: "" })).toContain("有效");
});

test("calendar validation accepts leap days and rejects invalid or reversed dates", () => {
  expect(reportRangeError({ from: "2024-02-29", to: "2024-03-01" })).toBeUndefined();
  expect(reportRangeError({ from: "2023-02-29", to: "2024-03-01" })).toContain("有效");
  expect(reportRangeError({ from: "2024-03-01", to: "2024-02-29" })).toContain("不可晚於");
});

test("extreme and expensive ranges are rejected; all-history may omit its start", () => {
  for (const range of [
    { from: "0001-01-01", to: "0001-01-02" },
    { from: "9999-01-01", to: "9999-12-31" },
    { from: "1800-01-01", to: "2024-02-29" },
  ]) expect(reportRangeError(range)).toBeTruthy();
  expect(reportRangeError({ from: "2000-01-01", to: "2024-01-01" }, true)).toContain("10 年");
  expect(reportRangeError({ from: "2000-01-01", to: "2024-01-01" }, false)).toBeUndefined();
  expect(reportRangeError({ to: "2024-02-29" })).toBeUndefined();
});
