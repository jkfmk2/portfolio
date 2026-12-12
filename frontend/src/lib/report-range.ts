import { todayISO } from "./format";

export type Preset = "thisMonth" | "lastMonth" | "thisYear" | "lastYear" | "custom";

export const BUILT_IN_PRESETS: { value: Preset; label: string }[] = [
  { value: "thisMonth", label: "本月" },
  { value: "lastMonth", label: "上月" },
  { value: "thisYear", label: "今年" },
  { value: "lastYear", label: "去年" },
];

export interface Range {
  from: string;
  to: string;
}

function iso(year: number, month: number, day: number): string {
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function lastDayOfMonth(year: number, month: number): number {
  return new Date(year, month, 0).getDate();
}

/**
 * Resolve a preset into an inclusive ``[from, to]`` range of ISO dates.
 * ``custom`` echoes the caller's own dates back unchanged.
 */
export function presetRange(
  preset: Preset,
  customFrom?: string,
  customTo?: string,
): Range {
  const today = todayISO();
  const [year, month] = today.split("-").map(Number);

  switch (preset) {
    case "thisMonth":
      return { from: iso(year, month, 1), to: today };
    case "lastMonth": {
      const prevYear = month === 1 ? year - 1 : year;
      const prevMonth = month === 1 ? 12 : month - 1;
      return {
        from: iso(prevYear, prevMonth, 1),
        to: iso(prevYear, prevMonth, lastDayOfMonth(prevYear, prevMonth)),
      };
    }
    case "lastYear":
      return { from: iso(year - 1, 1, 1), to: iso(year - 1, 12, 31) };
    case "custom":
      return { from: customFrom ?? "", to: customTo ?? "" };
    case "thisYear":
    default:
      return { from: iso(year, 1, 1), to: today };
  }
}

export type NetWorthPreset = "1m" | "3m" | "6m" | "1y" | "3y" | "all" | "custom";

export const NET_WORTH_PRESETS: { value: NetWorthPreset; label: string }[] = [
  { value: "1m", label: "近 1 月" },
  { value: "3m", label: "近 3 月" },
  { value: "6m", label: "近 6 月" },
  { value: "1y", label: "近 1 年" },
  { value: "3y", label: "近 3 年" },
  { value: "all", label: "全部" },
];

/** ``from`` is omitted for "all" so the backend can clamp to the first trade. */
export interface NetWorthRange {
  from?: string;
  to: string;
}

function monthsAgo(months: number): string {
  const [year, month, day] = todayISO().split("-").map(Number);
  const total = year * 12 + month - 1 - months;
  const targetYear = Math.floor(total / 12);
  const targetMonth = (total % 12) + 1;
  return iso(targetYear, targetMonth, Math.min(day, lastDayOfMonth(targetYear, targetMonth)));
}

export function netWorthPresetRange(
  preset: NetWorthPreset,
  customFrom?: string,
  customTo?: string,
): NetWorthRange {
  const today = todayISO();
  switch (preset) {
    case "1m":
      return { from: monthsAgo(1), to: today };
    case "3m":
      return { from: monthsAgo(3), to: today };
    case "6m":
      return { from: monthsAgo(6), to: today };
    case "3y":
      return { from: monthsAgo(36), to: today };
    case "all":
      return { from: undefined, to: today };
    case "custom":
      return { from: customFrom ?? "", to: customTo ?? "" };
    case "1y":
    default:
      return { from: monthsAgo(12), to: today };
  }
}

/** Validate before mounting report queries; empty custom fields are not defaults. */
export function reportRangeError(range: NetWorthRange, daily = false): string | undefined {
  const validDate = (value: string) => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
    const parsed = new Date(`${value}T00:00:00Z`);
    return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
  };
  if (!validDate(range.to) || (range.from !== undefined && !validDate(range.from))) {
    return "請填寫有效的開始與結束日期（YYYY-MM-DD）。";
  }
  if (range.from !== undefined && range.from > range.to) {
    return "開始日期不可晚於結束日期。";
  }
  if (range.to.startsWith("9999-") || range.from?.startsWith("0001-")) {
    return "查詢日期超出支援範圍，請使用 0002～9998 年的日期。";
  }
  if (range.from !== undefined) {
    const days = (Date.parse(range.to) - Date.parse(range.from)) / 86_400_000;
    if (days > 100 * 366) return "查詢期間不可超過 100 年，請縮短期間。";
    if (daily && days > 10 * 366) {
      return "每日淨值走勢期間不可超過 10 年，請縮短期間或改用週／月。";
    }
  }
  return undefined;
}
