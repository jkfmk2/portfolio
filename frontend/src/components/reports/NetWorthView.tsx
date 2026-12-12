import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowDownRight, ArrowUpRight, TriangleAlert } from "lucide-react";
import { useNetWorthHistory } from "../../lib/hooks";
import type { NetWorthHistoryParams, NetWorthInterval } from "../../lib/api";
import type { NetWorthRange } from "../../lib/report-range";
import { fmtDate, fmtMoney, fmtPct, pnlClass } from "../../lib/format";
import { Card, CardHeader, EmptyState, ErrorBanner, Loading } from "../ui";
import { Kpi } from "./Kpi";

export default function NetWorthView({
  range,
  interval,
}: {
  range: NetWorthRange;
  interval: NetWorthInterval;
}) {
  const params: NetWorthHistoryParams = {
    from: range.from,
    to: range.to,
    interval,
  };
  const { data, isLoading, error, refetch, isFetching } = useNetWorthHistory(params);

  if (error) return <ErrorBanner message={error.message} onRetry={() => { void refetch(); }} retrying={isFetching} />;
  if (isLoading || !data) return <Loading />;

  const currency = data.base_currency;
  const points = data.points;
  const first = points[0];
  const last = points[points.length - 1];
  const change = first && last ? last.total_value - first.total_value : 0;
  const changePct = first && first.total_value ? (change / Math.abs(first.total_value)) * 100 : null;
  const noData = points.length === 0 || points.every((point) => point.total_value === 0);

  const tickFormatter = (value: string) =>
    interval === "month" ? value.slice(0, 7) : value.slice(5);

  return (
    <>
      {data.warnings.length > 0 ? (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          <p className="flex items-center gap-1.5 font-medium">
            <TriangleAlert size={14} /> 提醒
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {data.warnings.slice(0, 6).map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {noData ? (
        <Card>
          <EmptyState
            title="此期間尚無總資產資料"
            description="先到交易頁記錄存入、買賣或股息，再回來看淨值走勢。"
          />
        </Card>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Kpi
              label="期初總資產"
              value={fmtMoney(first?.total_value, currency)}
              sub={fmtDate(data.from)}
            />
            <Kpi
              label="期末總資產"
              value={fmtMoney(last?.total_value, currency)}
              sub={fmtDate(data.to)}
              accent
            />
            <Kpi
              label="期間增減"
              value={`${change > 0 ? "+" : ""}${fmtMoney(change, currency)}`}
              sub={<span className={pnlClass(change)}>期末 − 期初</span>}
              icon={change >= 0 ? <ArrowUpRight size={16} /> : <ArrowDownRight size={16} />}
            />
            <Kpi
              label="增減幅度"
              value={changePct == null ? "—" : fmtPct(changePct)}
              sub={<span className={pnlClass(change)}>以期初總資產為基準</span>}
            />
          </div>

          <Card className="mt-4">
            <CardHeader
              title="總資產走勢"
              subtitle={`${points.length} 個資料點 · ${currency} 計價`}
            />
            <div className="h-80 px-2 pb-4 pr-4">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                  <defs>
                    <linearGradient id="netWorthFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#4f46e5" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#4f46e5" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tickFormatter={tickFormatter}
                    minTickGap={32}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "#94a3b8" }}
                  />
                  <YAxis
                    width={88}
                    tickFormatter={(value) => fmtMoney(Number(value), currency)}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fontSize: 11, fill: "#94a3b8" }}
                  />
                  <Tooltip
                    formatter={(value) => [fmtMoney(Number(value), currency), "總資產"]}
                    labelFormatter={(label) => fmtDate(String(label))}
                    contentStyle={{
                      borderRadius: 10,
                      border: "1px solid #e2e8f0",
                      fontSize: 12,
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="total_value"
                    stroke="#4f46e5"
                    strokeWidth={2}
                    fill="url(#netWorthFill)"
                    dot={false}
                    activeDot={{ r: 4 }}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <p className="mt-3 text-xs text-slate-400">
            期間增減 = 期末總資產 − 期初總資產，包含存入／提出等現金流，不代表投資損益；若要看報酬率請參考 IRR 報表。
          </p>
        </>
      )}
    </>
  );
}
