import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  ArrowDownRight,
  ArrowUpRight,
  Coins,
  Landmark,
  PiggyBank,
  TrendingUp,
  TriangleAlert,
} from "lucide-react";
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  BarChart,
  Bar,
  LabelList,
  XAxis,
  YAxis,
} from "recharts";
import { useSummary } from "../lib/hooks";
import BondPositions from "../components/BondPositions";
import { fmtDate, fmtMoney, fmtNumber, fmtPct, fmtPrice, fmtQty, pnlClass } from "../lib/format";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Loading,
  PageHeader,
  cn,
} from "../components/ui";

const PIE_COLORS = ["#4f46e5", "#0ea5e9", "#f59e0b", "#10b981", "#f43f5e", "#8b5cf6"];

function Stat({
  label,
  value,
  sub,
  icon,
  accent,
}: {
  label: string;
  value: string;
  sub?: ReactNode;
  icon: ReactNode;
  accent?: boolean;
}) {
  return (
    <Card tone={accent ? "accent" : undefined} className="p-5">
      <div className="flex items-start justify-between gap-3">
        <p className={cn("text-xs font-medium", accent ? "text-indigo-600" : "text-slate-500")}>
          {label}
        </p>
        <span
          className={cn(
            "flex h-8 w-8 items-center justify-center rounded-lg",
            accent ? "bg-indigo-100 text-indigo-600" : "bg-slate-100 text-slate-500",
          )}
        >
          {icon}
        </span>
      </div>
      <p
        className={cn(
          "tabular mt-3 text-2xl font-bold tracking-tight",
          accent ? "text-indigo-900" : "text-slate-900",
        )}
      >
        {value}
      </p>
      {sub ? (
        <div className={cn("mt-1.5 text-xs", accent ? "text-indigo-600" : "text-slate-500")}>
          {sub}
        </div>
      ) : null}
    </Card>
  );
}

export default function Dashboard() {
  const [allocView, setAllocView] = useState<"class" | "region">("class");
  const { data, isLoading, error, refetch, isFetching } = useSummary();

  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorBanner message={error?.message ?? "無法載入資料"} onRetry={() => { void refetch(); }} retrying={isFetching} />;

  const s = data;
  const currency = s.base_currency;
  const positive = s.unrealized_pnl >= 0;
  const isRegionView = allocView === "region";
  const allocation = isRegionView ? s.allocation_by_region : s.allocation_by_class;

  return (
    <div>
      <PageHeader
        title="資產總覽"
        description={`截至 ${fmtDate(s.as_of)} · 共 ${s.holdings_aggregated.length} 檔持倉${
          s.holdings.length !== s.holdings_aggregated.length
            ? `（${s.holdings.length} 筆）`
            : ""
        }、${s.accounts_count} 個帳戶`}
      />

      {s.warnings.length > 0 ? (
        <div className="mb-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
          <p className="flex items-center gap-1.5 font-medium">
            <TriangleAlert size={14} /> 提醒
          </p>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {s.warnings.slice(0, 6).map((w) => (
              <li key={w}>{w}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="總資產"
          value={fmtMoney(s.total_value, currency)}
          sub={`${currency} 計價`}
          icon={<PiggyBank size={16} />}
          accent
        />
        <Stat
          label="投資部位"
          value={fmtMoney(s.securities_value, currency)}
          sub={`成本 ${fmtMoney(s.cost_basis, currency)}`}
          icon={<TrendingUp size={16} />}
        />
        <Stat
          label="現金"
          value={fmtMoney(s.cash_value, currency)}
          sub={`${s.cash_positions.length} 個現金部位`}
          icon={<Coins size={16} />}
        />
        <Stat
          label="未實現損益"
          value={`${positive ? "+" : "-"}${fmtMoney(Math.abs(s.unrealized_pnl), currency)}`}
          sub={
            <span
              className={cn(
                "inline-flex items-center gap-1 font-medium",
                positive ? "text-emerald-600" : "text-rose-600",
              )}
            >
              {positive ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}
              {fmtPct(s.unrealized_pnl_pct)}
            </span>
          }
          icon={<Landmark size={16} />}
        />
      </div>

      <BondPositions holdings={s.holdings} asOf={s.as_of} />
      <div className="mt-4 grid gap-4 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader
            title="資產配置"
            subtitle={
              isRegionView
                ? `股票部位依地區，佔股票市值 ${fmtMoney(s.stock_value, currency)}`
                : "依資產屬性"
            }
            action={
              <div className="flex shrink-0 rounded-lg bg-slate-100 p-0.5 text-[11px] font-medium">
                <button
                  type="button"
                  onClick={() => setAllocView("class")}
                  className={cn(
                    "rounded-md px-2.5 py-1 transition",
                    isRegionView
                      ? "text-slate-500 hover:text-slate-700"
                      : "bg-white text-slate-800 shadow-sm",
                  )}
                >
                  資產屬性
                </button>
                <button
                  type="button"
                  onClick={() => setAllocView("region")}
                  className={cn(
                    "rounded-md px-2.5 py-1 transition",
                    isRegionView
                      ? "bg-white text-slate-800 shadow-sm"
                      : "text-slate-500 hover:text-slate-700",
                  )}
                >
                  股票地區
                </button>
              </div>
            }
          />
          <div className="grid items-center gap-2 p-4 sm:grid-cols-2">
            <div className="h-60">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={allocation}
                    dataKey="value"
                    nameKey="label"
                    innerRadius={62}
                    outerRadius={92}
                    paddingAngle={2}
                    strokeWidth={0}
                  >
                    {allocation.map((slice, index) => (
                      <Cell key={slice.key} fill={PIE_COLORS[index % PIE_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value) => fmtMoney(Number(value), currency)}
                    contentStyle={{
                      borderRadius: 10,
                      border: "1px solid #e2e8f0",
                      fontSize: 12,
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <ul className="space-y-3">
              {allocation.map((slice, index) => (
                <li key={slice.key}>
                  <div className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2 text-slate-600">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ background: PIE_COLORS[index % PIE_COLORS.length] }}
                      />
                      {slice.label}
                    </span>
                    <span className="tabular font-medium text-slate-800">
                      {fmtNumber(slice.pct, 1)}%
                    </span>
                  </div>
                  <p className="tabular mt-0.5 pl-[18px] text-xs text-slate-400">
                    {fmtMoney(slice.value, currency)}
                  </p>
                </li>
              ))}
              {allocation.length === 0 ? (
                <li className="text-sm text-slate-400">
                  {isRegionView ? "尚無股票部位" : "尚無資料"}
                </li>
              ) : null}
              {isRegionView && allocation.length > 0 ? (
                <li className="text-[10px] text-slate-400">
                  僅含股票部位；債券與現金不列入。
                </li>
              ) : null}
            </ul>
          </div>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader title="幣別曝險" subtitle="依曝險幣別，佔總資產比例（以基準幣別換算）" />
          <div className="h-44 px-2 pt-4">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={s.allocation_by_exposure}
                layout="vertical"
                margin={{ top: 0, right: 56, bottom: 0, left: 8 }}
              >
                <XAxis
                  type="number"
                  hide
                  domain={[
                    (dataMin: number) => Math.min(0, dataMin),
                    (dataMax: number) => Math.max(100, dataMax),
                  ]}
                />
                <YAxis
                  type="category"
                  dataKey="key"
                  axisLine={false}
                  tickLine={false}
                  width={40}
                  tick={{ fontSize: 12, fill: "#64748b" }}
                />
                <Tooltip
                  formatter={(value, _name, item) => {
                    const row = item?.payload as { key?: string; value?: number } | undefined;
                    return [
                      `${fmtNumber(Number(value), 1)}% · ${fmtMoney(Number(row?.value ?? 0), currency)}`,
                      row?.key ?? "",
                    ];
                  }}
                  contentStyle={{ borderRadius: 10, border: "1px solid #e2e8f0", fontSize: 12 }}
                />
                <Bar dataKey="pct" radius={[0, 6, 6, 0]} fill="#0ea5e9" barSize={18}>
                  <LabelList
                    dataKey="pct"
                    position="right"
                    formatter={(value) => `${fmtNumber(Number(value), 1)}%`}
                    className="fill-slate-600 text-[11px]"
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="px-5 pb-3 text-[10px] text-slate-400">
            跨境 ETF（如 00662）以曝險幣別計入；交易與成本仍以計價幣別計算。
          </p>
          <div className="border-t border-slate-100 px-5 py-4">
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-medium text-slate-500">已實現 / 收益</p>
              <Link
                to="/reports"
                className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-500 transition hover:text-slate-800"
              >
                查看報表 <ArrowUpRight size={12} />
              </Link>
            </div>
            <div className="mt-2 flex gap-6">
              <div>
                <p className="text-[11px] text-slate-400">已實現損益</p>
                <p className={cn("tabular text-sm font-semibold", pnlClass(s.realized_pnl))}>
                  {fmtMoney(s.realized_pnl, currency)}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-slate-400">股息 / 利息</p>
                <p className="tabular text-sm font-semibold text-slate-800">
                  {fmtMoney(s.income, currency)}
                </p>
              </div>
            </div>
          </div>
        </Card>
      </div>

      <Card className="mt-4">
        <CardHeader
          title="持倉明細"
          subtitle={`${s.holdings_aggregated.length} 檔`}
          action={
            <span className="rounded-lg bg-slate-50 px-2 py-1 text-[11px] text-slate-500">
              市值以 {currency} 計價
            </span>
          }
        />
        {s.holdings_aggregated.length === 0 ? (
          <EmptyState title="尚無持倉" description="新增一筆買入交易後，這裡會自動出現持倉。" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2.5 font-medium">標的</th>
                  <th className="px-3 py-2.5 font-medium">類型</th>
                  <th className="px-3 py-2.5 text-right font-medium">數量</th>
                  <th className="px-3 py-2.5 text-right font-medium">均價</th>
                  <th className="px-3 py-2.5 text-right font-medium">現價</th>
                  <th className="px-3 py-2.5 text-right font-medium">市值</th>
                  <th className="px-3 py-2.5 text-right font-medium">未實現損益</th>
                  <th className="px-5 py-2.5 text-right font-medium">比重</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {s.holdings_aggregated.map((h) => (
                  <tr key={h.instrument_id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3">
                      <p className="font-semibold text-slate-800">{h.symbol}</p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {h.name || "—"} ·{" "}
                        {h.account_count === 1 ? (
                          <Link
                            to={`/accounts/${h.account_ids[0]}`}
                            className="hover:text-slate-700 hover:underline"
                          >
                            {h.account_names[0]}
                          </Link>
                        ) : (
                          <span title={h.account_names.join("、")}>
                            {h.account_count} 個帳戶
                          </span>
                        )}
                      </p>
                    </td>
                    <td className="px-3 py-3">
                      <Badge tone={h.asset_type}>{h.asset_label}</Badge>
                      {h.asset_class === "stock" ? (
                        <p className="mt-0.5 text-[10px] text-slate-400">{h.region_label}</p>
                      ) : null}
                    </td>
                    <td className="tabular px-3 py-3 text-right text-slate-700">
                      {fmtQty(h.quantity)}
                    </td>
                    <td className="tabular px-3 py-3 text-right text-slate-600">
                      {fmtPrice(h.avg_cost)}
                      <span className="ml-1 text-[10px] text-slate-400">
                        {h.exposure_currency !== h.currency
                          ? `${h.currency}→${h.exposure_currency}`
                          : h.currency}
                      </span>
                    </td>
                    <td className="tabular px-3 py-3 text-right text-slate-600">
                      {fmtPrice(h.price)}
                      {h.price_source === "cost" ? (
                        <span className="ml-1 rounded bg-amber-50 px-1 text-[10px] text-amber-600">
                          成本
                        </span>
                      ) : null}
                    </td>
                    <td className="tabular px-3 py-3 text-right font-medium text-slate-800">
                      {fmtMoney(h.market_value_base, currency)}
                    </td>
                    <td className="tabular px-3 py-3 text-right">
                      <p className={cn("font-medium", pnlClass(h.unrealized_pnl_base))}>
                        {fmtMoney(h.unrealized_pnl_base, currency)}
                      </p>
                      <p className={cn("text-[11px]", pnlClass(h.unrealized_pnl_base))}>
                        {fmtPct(h.unrealized_pnl_pct)}
                      </p>
                    </td>
                    <td className="tabular px-5 py-3 text-right text-slate-500">
                      {fmtNumber(h.weight_pct, 1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card className="mt-4">
        <CardHeader title="現金部位" subtitle="由交易流水自動推算" />
        {s.cash_positions.length === 0 ? (
          <EmptyState title="尚無現金餘額" description="存入現金或記錄股息後會顯示在這裡。" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2.5 font-medium">帳戶</th>
                  <th className="px-3 py-2.5 font-medium">幣別</th>
                  <th className="px-3 py-2.5 text-right font-medium">金額</th>
                  <th className="px-3 py-2.5 text-right font-medium">換算</th>
                  <th className="px-5 py-2.5 text-right font-medium">比重</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {s.cash_positions.map((p, index) => (
                  <tr key={`${p.account_id}-${p.currency}-${index}`} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3 font-medium text-slate-700">
                      <Link
                        to={`/accounts/${p.account_id}`}
                        className="hover:text-slate-900 hover:underline"
                      >
                        {p.account_name}
                      </Link>
                    </td>
                    <td className="px-3 py-3 text-slate-500">{p.currency}</td>
                    <td className="tabular px-3 py-3 text-right text-slate-700">
                      {fmtMoney(p.amount, p.currency, 2)}
                    </td>
                    <td className="tabular px-3 py-3 text-right font-medium text-slate-800">
                      {fmtMoney(p.value_base, currency)}
                    </td>
                    <td className="tabular px-5 py-3 text-right text-slate-500">
                      {fmtNumber(p.weight_pct, 1)}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
