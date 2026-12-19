import { useEffect, useMemo, useState } from "react";
import { ApiError } from "../lib/api-error";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, RefreshCw, Trash2 } from "lucide-react";
import {
  deleteFxRate,
  deletePrice,
  updateMarketData,
  upsertFxRate,
  upsertPrice,
} from "../lib/api";
import { useFxRates, useInstruments, useMeta, usePrices, useSummary } from "../lib/hooks";
import { fmtDate, fmtNumber, fmtPrice, todayISO } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
} from "../components/ui";

export default function SettingsPage() {
  const { data: meta } = useMeta();
  const { data: instruments } = useInstruments();
  const fxQuery = useFxRates();
  const priceQuery = usePrices();
  const { data: fxRates, isLoading: fxLoading } = fxQuery;
  const { data: prices, isLoading: pricesLoading } = priceQuery;
  const { data: summary } = useSummary();
  const queryClient = useQueryClient();
  const [cooldownUntil, setCooldownUntil] = useState(0);
  const [now, setNow] = useState(Date.now);
  const cooldownSeconds = Math.max(0, Math.ceil((cooldownUntil - now) / 1000));

  useEffect(() => {
    if (!cooldownUntil) return;
    const timer = window.setInterval(() => {
      const current = Date.now();
      setNow(current);
      if (current >= cooldownUntil) setCooldownUntil(0);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [cooldownUntil]);

  const [base, setBase] = useState("USD");
  const [quote, setQuote] = useState("TWD");
  const [fxDate, setFxDate] = useState(todayISO());
  const [fxRate, setFxRate] = useState("");

  const [priceInstrument, setPriceInstrument] = useState("");
  const [priceDate, setPriceDate] = useState(todayISO());
  const [priceValue, setPriceValue] = useState("");
  const percentBond = instruments?.find((i) => i.id === Number(priceInstrument))?.quote_convention === "percent";

  const symbolOf = useMemo(() => {
    const map = new Map<number, string>();
    instruments?.forEach((i) => map.set(i.id, i.symbol));
    return map;
  }, [instruments]);

  const marketMutation = useMutation({
    mutationFn: updateMarketData,
    onMutate: () => {
      const started = Date.now();
      setNow(started);
      setCooldownUntil(started + 60_000);
    },
    onError: (error) => {
      const current = Date.now();
      setNow(current);
      if (error instanceof ApiError && error.retryAfter !== undefined) {
        setCooldownUntil(current + error.retryAfter * 1000);
      } else if (error instanceof ApiError && error.status < 500 && error.status !== 429) {
        setCooldownUntil(0);
      }
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["prices"] });
      queryClient.invalidateQueries({ queryKey: ["fx-rates"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
    },
  });

  const fxMutation = useMutation({
    mutationFn: upsertFxRate,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["fx-rates"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
      setFxRate("");
    },
  });

  const priceMutation = useMutation({
    mutationFn: upsertPrice,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["prices"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
      setPriceValue("");
    },
  });

  const removeFx = useMutation({
    mutationFn: deleteFxRate,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["fx-rates"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
    },
  });

  const removePrice = useMutation({
    mutationFn: deletePrice,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["prices"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
    },
  });

  return (
    <div>
      <PageHeader
        title="設定"
        description="價格與匯率自動更新：台股走 TWSE / TPEx，其他標的走 Yahoo Finance，匯率走 Frankfurter"
      />

      <Card className="p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-sm font-semibold text-slate-800">市場資料更新</p>
            <p className="mt-1 text-xs text-slate-500">
              抓取最近交易日收盤價與最新匯率；同日期資料會被自動更新覆蓋，包含手動輸入值。
            </p>
          </div>
          <Button
            size="md"
            onClick={() => marketMutation.mutate()}
            disabled={marketMutation.isPending || cooldownSeconds > 0}
          >
            <RefreshCw
              size={15}
              className={marketMutation.isPending ? "animate-spin" : ""}
            />
            {marketMutation.isPending ? "更新中..." : cooldownSeconds > 0 ? `${cooldownSeconds} 秒後可更新` : "立即更新"}
          </Button>
        </div>
        {marketMutation.error ? (
          <p className="mt-3 text-xs text-rose-600">
            {String(marketMutation.error.message)}
          </p>
        ) : null}
        {marketMutation.data ? (
          <div className="mt-4 grid gap-2 text-xs text-slate-600 sm:grid-cols-3">
            <p>
              價格：新增 {marketMutation.data.prices.added}、更新{" "}
              {marketMutation.data.prices.updated}、略過{" "}
              {marketMutation.data.prices.skipped}
            </p>
            <p>
              匯率：新增 {marketMutation.data.fx_rates.added}、更新{" "}
              {marketMutation.data.fx_rates.updated}、略過{" "}
              {marketMutation.data.fx_rates.skipped}
            </p>
            <p className="sm:text-right">
              更新時間 {marketMutation.data.updated_at.slice(0, 16).replace("T", " ")}
            </p>
            {marketMutation.data.errors.length ? (
              <ul className="sm:col-span-3 space-y-1 text-rose-600">
                {marketMutation.data.errors.map((message, index) => (
                  <li key={`${index}-${message}`}>{message}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card className="p-5">
          <p className="text-xs font-medium text-slate-500">基準幣別</p>
          <p className="mt-1 text-2xl font-bold text-slate-900">
            {meta?.base_currency ?? "TWD"}
          </p>
          <p className="mt-1 text-xs text-slate-400">
            所有總資產與配置皆換算為此幣別
          </p>
        </Card>
        <Card className="p-5">
          <p className="text-xs font-medium text-slate-500">總資產</p>
          <p className="tabular mt-1 text-2xl font-bold text-slate-900">
            {summary ? `${summary.base_currency} ${fmtNumber(summary.total_value, 0)}` : "—"}
          </p>
          <p className="mt-1 text-xs text-slate-400">依目前最新價格與匯率估算</p>
        </Card>
        <Card className="p-5">
          <p className="text-xs font-medium text-slate-500">資料筆數</p>
          <div className="mt-2 flex gap-5 text-sm">
            <div>
              <p className="tabular text-lg font-semibold text-slate-900">
                {instruments?.length ?? 0}
              </p>
              <p className="text-[11px] text-slate-400">標的</p>
            </div>
            <div>
              <p className="tabular text-lg font-semibold text-slate-900">{prices?.length ?? 0}</p>
              <p className="text-[11px] text-slate-400">價格</p>
            </div>
            <div>
              <p className="tabular text-lg font-semibold text-slate-900">{fxRates?.length ?? 0}</p>
              <p className="text-[11px] text-slate-400">匯率</p>
            </div>
          </div>
        </Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="匯率" subtitle="1 單位基準幣別 = ? 報價幣別" />
          <div className="grid grid-cols-2 gap-3 border-b border-slate-100 px-5 py-4 sm:grid-cols-5">
            <Field label="基準">
              <Select value={base} onChange={(e) => setBase(e.target.value)}>
                {meta?.currencies.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="報價">
              <Select value={quote} onChange={(e) => setQuote(e.target.value)}>
                {meta?.currencies.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="日期">
              <Input type="date" value={fxDate} onChange={(e) => setFxDate(e.target.value)} />
            </Field>
            <Field label="匯率">
              <Input
                type="number"
                step="any"
                placeholder="31.5"
                value={fxRate}
                onChange={(e) => setFxRate(e.target.value)}
              />
            </Field>
            <div className="flex items-end">
              <Button
                className="w-full"
                size="md"
                onClick={() =>
                  fxMutation.mutate({
                    base_currency: base,
                    quote_currency: quote,
                    date: fxDate,
                    rate: Number(fxRate),
                  })
                }
                disabled={!fxRate || base === quote || fxMutation.isPending}
              >
                <Plus size={15} /> 儲存
              </Button>
            </div>
          </div>
          {fxMutation.error ? (
            <p className="px-5 pt-3 text-xs text-rose-600">{String(fxMutation.error.message)}</p>
          ) : null}
          {fxQuery.error ? (
            <ErrorBanner message={`無法載入匯率：${fxQuery.error.message}`} onRetry={() => { void fxQuery.refetch(); }} retrying={fxQuery.isFetching} />
          ) : fxLoading ? (
            <Loading />
          ) : !fxRates || fxRates.length === 0 ? (
            <EmptyState title="尚無匯率" description="新增 USD → TWD 匯率以正確換算美股部位。" />
          ) : (
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white">
                  <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                    <th className="px-5 py-2 font-medium">日期</th>
                    <th className="px-3 py-2 font-medium">幣別對</th>
                    <th className="px-3 py-2 text-right font-medium">匯率</th>
                    <th className="px-3 py-2 font-medium">來源</th>
                    <th className="px-5 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {fxRates.map((r) => (
                    <tr key={r.id}>
                      <td className="tabular px-5 py-2.5 text-slate-600">{fmtDate(r.date)}</td>
                      <td className="px-3 py-2.5">
                        <Badge tone="neutral">
                          {r.base_currency} → {r.quote_currency}
                        </Badge>
                      </td>
                      <td className="tabular px-3 py-2.5 text-right font-medium text-slate-800">
                        {fmtNumber(r.rate, 4)}
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge tone="neutral">{r.source}</Badge>
                      </td>
                      <td className="px-5 py-2.5 text-right">
                        <button
                          onClick={() => removeFx.mutate(r.id)}
                          className="rounded-lg p-1.5 text-slate-300 hover:bg-rose-50 hover:text-rose-600"
                          aria-label="刪除"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card>
          <CardHeader title="價格" subtitle="可手動輸入；自動更新會覆蓋同日期資料" />
          <div className="grid grid-cols-2 gap-3 border-b border-slate-100 px-5 py-4 sm:grid-cols-4">
            <Field label="標的" className="col-span-2 sm:col-span-1">
              <Select
                value={priceInstrument}
                onChange={(e) => { setPriceInstrument(e.target.value); setPriceValue(""); }}
              >
                <option value="">選擇</option>
                {instruments?.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.symbol}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="日期">
              <Input type="date" value={priceDate} onChange={(e) => setPriceDate(e.target.value)} />
            </Field>
            <Field label={percentBond ? "評估報價（每 100 面額）" : "收盤價"}>
              <Input
                type="number"
                step="any"
                placeholder="950"
                value={priceValue}
                onChange={(e) => setPriceValue(e.target.value)}
              />
            </Field>
            <div className="flex items-end">
              <Button
                className="w-full"
                onClick={() =>
                  priceMutation.mutate({
                    instrument_id: Number(priceInstrument),
                    date: priceDate,
                    ...(percentBond ? { bond_quote: Number(priceValue) } : { close: Number(priceValue) }),
                  })
                }
                disabled={!priceInstrument || !priceValue || priceMutation.isPending}
              >
                <Plus size={15} /> 儲存
              </Button>
            </div>
          </div>
          {priceMutation.error ? (
            <p className="px-5 pt-3 text-xs text-rose-600">
              {String(priceMutation.error.message)}
            </p>
          ) : null}
          {priceQuery.error ? (
            <ErrorBanner message={`無法載入價格：${priceQuery.error.message}`} onRetry={() => { void priceQuery.refetch(); }} retrying={priceQuery.isFetching} />
          ) : pricesLoading ? (
            <Loading />
          ) : !prices || prices.length === 0 ? (
            <EmptyState title="尚無價格" description="沒有價格的標的會暫以平均成本估值。" />
          ) : (
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white">
                  <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                    <th className="px-5 py-2 font-medium">日期</th>
                    <th className="px-3 py-2 font-medium">標的</th>
                    <th className="px-3 py-2 text-right font-medium">每單位實際價格</th>
                    <th className="px-3 py-2 font-medium">來源</th>
                    <th className="px-5 py-2" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {prices.slice(0, 100).map((p) => (
                    <tr key={p.id}>
                      <td className="tabular px-5 py-2.5 text-slate-600">{fmtDate(p.date)}</td>
                      <td className="px-3 py-2.5 font-medium text-slate-700">
                        {symbolOf.get(p.instrument_id) ?? p.instrument_id}
                      </td>
                      <td className="tabular px-3 py-2.5 text-right font-medium text-slate-800">
                        {fmtPrice(p.close)}
                        <span className="ml-1 text-[10px] text-slate-400">{p.currency}</span>
                      </td>
                      <td className="px-3 py-2.5">
                        <Badge tone="neutral">{p.source}</Badge>
                      </td>
                      <td className="px-5 py-2.5 text-right">
                        <button
                          onClick={() => removePrice.mutate(p.id)}
                          className="rounded-lg p-1.5 text-slate-300 hover:bg-rose-50 hover:text-rose-600"
                          aria-label="刪除"
                        >
                          <Trash2 size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
