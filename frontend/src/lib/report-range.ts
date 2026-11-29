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
      return { from: customFrom ?? today, to: customTo ?? today };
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
      return { from: customFrom || undefined, to: customTo || today };
    case "1y":
    default:
      return { from: monthsAgo(12), to: today };
  }
}
