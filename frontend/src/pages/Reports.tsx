import { useMemo, useState } from "react";
import { CalendarRange } from "lucide-react";
import { useAccounts } from "../lib/hooks";
import type { NetWorthInterval } from "../lib/api";
import type { NetWorthPreset, Preset } from "../lib/report-range";
import {
  BUILT_IN_PRESETS,
  NET_WORTH_PRESETS,
  netWorthPresetRange,
  presetRange,
  reportRangeError,
} from "../lib/report-range";
import { fmtDate } from "../lib/format";
import { Button, Card, ErrorBanner, Input, PageHeader, Select, cn } from "../components/ui";
import IncomeReportView from "../components/reports/IncomeReportView";
import IrrReportView from "../components/reports/IrrReportView";
import NetWorthView from "../components/reports/NetWorthView";

type ReportTab = "income" | "irr" | "netWorth";

const TABS: { value: ReportTab; label: string }[] = [
  { value: "income", label: "收益報表" },
  { value: "irr", label: "IRR 報表" },
  { value: "netWorth", label: "淨值走勢" },
];

const INTERVALS: { value: NetWorthInterval; label: string }[] = [
  { value: "day", label: "日" },
  { value: "week", label: "週" },
  { value: "month", label: "月" },
];

export default function Reports() {
  const [tab, setTab] = useState<ReportTab>("income");

  const [preset, setPreset] = useState<Preset>("thisYear");
  const [customFrom, setCustomFrom] = useState(() => presetRange("thisYear").from);
  const [customTo, setCustomTo] = useState(() => presetRange("thisYear").to);
  const [accountId, setAccountId] = useState("");

  const [netPreset, setNetPreset] = useState<NetWorthPreset>("1y");
  const [netCustomFrom, setNetCustomFrom] = useState(
    () => netWorthPresetRange("1y").from ?? "",
  );
  const [netCustomTo, setNetCustomTo] = useState(() => netWorthPresetRange("1y").to);
  const [interval, setInterval] = useState<NetWorthInterval>("day");

  const { data: accounts } = useAccounts();

  const range = useMemo(
    () => presetRange(preset, customFrom, customTo),
    [preset, customFrom, customTo],
  );
  const netRange = useMemo(
    () => netWorthPresetRange(netPreset, netCustomFrom, netCustomTo),
    [netPreset, netCustomFrom, netCustomTo],
  );
  const rangeError = reportRangeError(
    tab === "netWorth" ? netRange : range,
    tab === "netWorth" && interval === "day",
  );

  const accountLabel = accountId
    ? (accounts?.find((account) => String(account.id) === accountId)?.name ?? "帳戶")
    : "所有帳戶";

  function selectNetPreset(value: NetWorthPreset) {
    if (value === "custom") {
      const current = netWorthPresetRange(netPreset, netCustomFrom, netCustomTo);
      setNetCustomFrom(current.from ?? netWorthPresetRange("1y").from ?? "");
      setNetCustomTo(current.to);
    }
    setNetPreset(value);
    setInterval(value === "all" || value === "3y" ? "month" : "day");
  }

  return (
    <div>
      <PageHeader title="報表" description="收益、IRR 與淨值走勢" />

      <div className="mb-4 inline-flex rounded-xl bg-white p-1 ring-1 ring-slate-200">
        {TABS.map((item) => (
          <button
            key={item.value}
            type="button"
            onClick={() => setTab(item.value)}
            className={cn(
              "rounded-lg px-3 py-1.5 text-xs font-medium transition",
              tab === item.value
                ? "bg-slate-900 text-white shadow-sm"
                : "text-slate-500 hover:text-slate-800",
            )}
          >
            {item.label}
          </button>
        ))}
      </div>

      <Card className="mb-4 p-4">
        <div className="flex flex-wrap items-center gap-2">
          {tab === "netWorth"
            ? NET_WORTH_PRESETS.map((item) => (
                <Button
                  key={item.value}
                  size="sm"
                  variant={netPreset === item.value ? "primary" : "secondary"}
                  onClick={() => selectNetPreset(item.value)}
                >
                  {item.label}
                </Button>
              ))
            : BUILT_IN_PRESETS.map((item) => (
                <Button
                  key={item.value}
                  size="sm"
                  variant={preset === item.value ? "primary" : "secondary"}
                  onClick={() => setPreset(item.value)}
                >
                  {item.label}
                </Button>
              ))}
          <Button
            size="sm"
            variant={
              (tab === "netWorth" ? netPreset : preset) === "custom" ? "primary" : "secondary"
            }
            onClick={() =>
              tab === "netWorth" ? selectNetPreset("custom") : setPreset("custom")
            }
          >
            <CalendarRange size={14} /> 自訂
          </Button>

          {tab === "netWorth" ? (
            <div className="ml-auto flex items-center gap-1 rounded-lg bg-slate-100 p-0.5">
              {INTERVALS.map((item) => (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => setInterval(item.value)}
                  className={cn(
                    "rounded-md px-2.5 py-1 text-xs font-medium transition",
                    interval === item.value
                      ? "bg-white text-slate-900 shadow-sm"
                      : "text-slate-500 hover:text-slate-800",
                  )}
                >
                  {item.label}
                </button>
              ))}
            </div>
          ) : tab === "income" ? (
            <div className="ml-auto flex flex-wrap items-center gap-2">
              <Select
                className="w-auto min-w-40"
                value={accountId}
                onChange={(e) => setAccountId(e.target.value)}
              >
                <option value="">所有帳戶</option>
                {accounts?.map((account) => (
                  <option key={account.id} value={account.id}>
                    {account.name}
                  </option>
                ))}
              </Select>
            </div>
          ) : null}
        </div>

        {tab === "netWorth" ? (
          netPreset === "custom" ? (
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-500">期間</span>
              <Input
                type="date"
                className="w-auto"
                value={netCustomFrom}
                onChange={(e) => setNetCustomFrom(e.target.value)}
              />
              <span className="text-xs text-slate-400">～</span>
              <Input
                type="date"
                className="w-auto"
                value={netCustomTo}
                onChange={(e) => setNetCustomTo(e.target.value)}
              />
            </div>
          ) : null
        ) : preset === "custom" ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-xs text-slate-500">期間</span>
            <Input
              type="date"
              className="w-auto"
              value={customFrom}
              onChange={(e) => setCustomFrom(e.target.value)}
            />
            <span className="text-xs text-slate-400">～</span>
            <Input
              type="date"
              className="w-auto"
              value={customTo}
              onChange={(e) => setCustomTo(e.target.value)}
            />
          </div>
        ) : null}

        {!rangeError ? <p className="mt-3 text-xs text-slate-400">
          {tab === "netWorth" ? (
            <>
              {netRange.from ? fmtDate(netRange.from) : "最早交易日"} ～ {fmtDate(netRange.to)} ·
              所有帳戶・總資產
            </>
          ) : (
            <>
              {fmtDate(range.from)} ～ {fmtDate(range.to)} ·{" "}
              {tab === "irr" ? "所有帳戶・總資產" : accountLabel}
            </>
          )}
        </p> : null}
      </Card>

      {rangeError ? <ErrorBanner message={rangeError} /> : tab === "income" ? (
        <IncomeReportView
          range={range}
          accountId={accountId ? Number(accountId) : undefined}
        />
      ) : tab === "irr" ? (
        <IrrReportView range={range} />
      ) : (
        <NetWorthView range={netRange} interval={interval} />
      )}
    </div>
  );
}
