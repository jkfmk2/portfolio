import { useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import {
  createInstrument,
  deleteInstrument,
  updateInstrument,
  type AssetClass,
  type AssetType,
  type Instrument,
} from "../lib/api";
import { useInstruments, useMeta, useSummary } from "../lib/hooks";
import { fmtMoney } from "../lib/format";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Loading,
  Modal,
  PageHeader,
  Select,
  Textarea,
} from "../components/ui";

const EMPTY = {
  symbol: "",
  name: "",
  asset_type: "stock" as AssetType,
  asset_class: "stock" as AssetClass,
  currency: "TWD",
  exposure_currency: "",
  region: "",
  market: "TW",
  exchange: "",
  face_value: "",
  bond_kind: "",
  quote_convention: "",
  cusip: "",
  day_count: "",
  issue_quote: "",
  coupon_rate: "",
  coupon_frequency: "2",
  maturity_date: "",
  issue_date: "",
  isin: "",
  credit_rating: "",
  interest_rate: "",
  note: "",
};

type FormState = typeof EMPTY;

const numberText = (value: number | null | undefined) =>
  value == null ? "" : String(value);

const hasAssetClass = (type: AssetType): type is "stock" | "etf" =>
  type === "stock" || type === "etf";

const assetClassOf = (i: Instrument): AssetClass =>
  hasAssetClass(i.asset_type) ? i.asset_class ?? "stock" : i.asset_type;

function toForm(i: Instrument): FormState {
  return {
    symbol: i.symbol,
    name: i.name ?? "",
    asset_type: i.asset_type,
    asset_class: i.asset_class ?? "stock",
    currency: i.currency,
    exposure_currency: i.exposure_currency ?? "",
    region: i.region ?? "",
    market: i.market,
    exchange: i.exchange ?? "",
    face_value: numberText(i.face_value),
    bond_kind: i.bond_kind ?? "",
    quote_convention: i.quote_convention ?? "",
    cusip: i.cusip ?? "",
    day_count: i.day_count ?? "",
    issue_quote: numberText(i.issue_quote),
    coupon_rate: numberText(i.coupon_rate),
    coupon_frequency: numberText(i.coupon_frequency),
    maturity_date: i.maturity_date ?? "",
    issue_date: i.issue_date ?? "",
    isin: i.isin ?? "",
    credit_rating: i.credit_rating ?? "",
    interest_rate: numberText(i.interest_rate),
    note: i.note ?? "",
  };
}

export default function Instruments() {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Instrument | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY);
  const { data: instruments, isLoading, error, refetch, isFetching } = useInstruments();
  const { data: meta } = useMeta();
  const { data: summary } = useSummary();
  const queryClient = useQueryClient();

  const set = (key: keyof typeof EMPTY, value: string) =>
    setForm((prev) => ({ ...prev, [key]: value }));

  const canSetAssetClass = hasAssetClass(form.asset_type);
  const isStockForm = canSetAssetClass && form.asset_class === "stock";

  const valueByInstrument = useMemo(() => {
    const map = new Map<number, number>();
    summary?.holdings.forEach((h) => {
      map.set(h.instrument_id, (map.get(h.instrument_id) ?? 0) + h.market_value_base);
    });
    return map;
  }, [summary]);

  const save = useMutation({
    mutationFn: ({ id, payload }: { id?: number; payload: Partial<Instrument> }) =>
      id ? updateInstrument(id, payload) : createInstrument(payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["instruments"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
      setOpen(false);
      setEditing(null);
      setForm(EMPTY);
    },
  });

  const remove = useMutation({
    mutationFn: deleteInstrument,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["instruments"] }),
    onError: (err: Error) => {
      window.alert(
        err.message === "instrument_has_transactions"
          ? "此標的已有交易紀錄，無法刪除。"
          : `刪除失敗：${err.message}`,
      );
    },
  });

  const submit = () => {
    const payload: Record<string, unknown> = {
      symbol: form.symbol,
      name: form.name,
      asset_type: form.asset_type,
      asset_class: canSetAssetClass ? form.asset_class : null,
      currency: form.currency,
      exposure_currency:
        form.asset_type === "cash" ? null : form.exposure_currency || null,
      region: isStockForm ? form.region || null : null,
      market: form.market,
      exchange: form.exchange || null,
      note: form.note || null,
    };
    const isBond = form.asset_type === "bond";
    payload.bond_kind = isBond ? form.bond_kind || null : null;
    payload.quote_convention = isBond ? form.quote_convention || null : null;
    payload.cusip = isBond ? form.cusip.toUpperCase() || null : null;
    payload.day_count = isBond ? form.day_count || null : null;
    payload.issue_quote = isBond && form.issue_quote ? Number(form.issue_quote) : null;
    payload.face_value = isBond && form.face_value ? Number(form.face_value) : null;
    payload.coupon_rate = isBond && form.coupon_rate ? Number(form.coupon_rate) : null;
    payload.coupon_frequency =
      isBond && form.coupon_frequency ? Number(form.coupon_frequency) : null;
    payload.maturity_date = isBond ? form.maturity_date || null : null;
    payload.issue_date = isBond ? form.issue_date || null : null;
    payload.isin = isBond ? form.isin || null : null;
    payload.credit_rating = isBond ? form.credit_rating || null : null;
    payload.interest_rate =
      form.asset_type === "cash" && form.interest_rate ? Number(form.interest_rate) : null;

    save.mutate({ id: editing?.id, payload: payload as Partial<Instrument> });
  };

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY);
    setOpen(true);
  };

  const openEdit = (i: Instrument) => {
    setEditing(i);
    setForm(toForm(i));
    setOpen(true);
  };

  const defaultRegion = meta?.market_regions[form.market] ?? "other";
  const defaultRegionLabel =
    meta?.regions.find((r) => r.value === defaultRegion)?.label ?? "其他";

  return (
    <div>
      <PageHeader
        title="投資標的"
        description="股票、ETF、債券與現金標的的主檔"
        action={
          <Button onClick={openCreate}>
            <Plus size={16} /> 新增標的
          </Button>
        }
      />

      <Card>
        {error ? (
          <ErrorBanner message={`無法載入標的：${error.message}`} onRetry={() => { void refetch(); }} retrying={isFetching} />
        ) : isLoading ? (
          <Loading />
        ) : !instruments || instruments.length === 0 ? (
          <EmptyState
            title="還沒有標的"
            description="新增股票、ETF 或債券後，就能在交易中選取。"
            action={
              <Button onClick={openCreate}>
                <Plus size={16} /> 新增標的
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[880px] text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2.5 font-medium">標的</th>
                  <th className="px-3 py-2.5 font-medium">類型</th>
                  <th className="px-3 py-2.5 font-medium">資產屬性</th>
                  <th className="px-3 py-2.5 font-medium">市場</th>
                  <th className="px-3 py-2.5 font-medium">幣別</th>
                  <th className="px-3 py-2.5 font-medium">債券 / 現金資訊</th>
                  <th className="px-3 py-2.5 text-right font-medium">持倉市值</th>
                  <th className="px-5 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {instruments.map((i) => (
                  <tr key={i.id} className="hover:bg-slate-50/60">
                    <td className="px-5 py-3">
                      <p className="font-semibold text-slate-800">{i.symbol}</p>
                      <p className="text-xs text-slate-400">{i.name || "—"}</p>
                    </td>
                    <td className="px-3 py-3">
                      <Badge tone={i.asset_type}>
                        {meta?.asset_types.find((t) => t.value === i.asset_type)?.label ??
                          i.asset_type}
                      </Badge>
                    </td>
                    <td className="px-3 py-3">
                      <Badge tone={assetClassOf(i)}>{i.asset_class_label}</Badge>
                      {assetClassOf(i) === "stock" ? (
                        <p className="mt-0.5 text-[10px] text-slate-400">
                          {i.region_label}
                          {i.region ? "" : "（依市場）"}
                        </p>
                      ) : null}
                    </td>
                    <td className="px-3 py-3 text-slate-600">{i.market || "—"}</td>
                    <td className="px-3 py-3 text-slate-600">
                      {i.currency}
                      {i.exposure_currency && i.exposure_currency !== i.currency ? (
                        <span className="ml-1 text-[10px] text-slate-400">
                          曝險 {i.exposure_currency}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-3 py-3 text-xs text-slate-500">
                      {i.asset_type === "bond" ? (
                        <>
                          {i.coupon_rate != null ? `票息 ${i.coupon_rate}%` : "—"}
                          {i.maturity_date ? ` · 到期 ${i.maturity_date}` : ""}
                          {i.face_value != null ? ` · 面額 ${i.face_value}` : ""}
                        </>
                      ) : i.asset_type === "cash" ? (
                        i.interest_rate != null ? `利率 ${i.interest_rate}%` : "—"
                      ) : (
                        i.exchange || "—"
                      )}
                    </td>
                    <td className="tabular px-3 py-3 text-right font-medium text-slate-800">
                      {valueByInstrument.get(i.id)
                        ? fmtMoney(valueByInstrument.get(i.id)!, summary?.base_currency ?? "TWD")
                        : "—"}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="flex justify-end gap-1">
                        <button
                          onClick={() => openEdit(i)}
                          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-100 hover:text-slate-700"
                          aria-label="編輯"
                        >
                          <Pencil size={15} />
                        </button>
                        <button
                          onClick={() => {
                            if (window.confirm(`刪除標的「${i.symbol}」？`)) remove.mutate(i.id);
                          }}
                          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-rose-50 hover:text-rose-600"
                          aria-label="刪除"
                        >
                          <Trash2 size={15} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Modal
        open={open}
        title={editing ? `編輯標的 ${editing.symbol}` : "新增標的"}
        width="max-w-2xl"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              取消
            </Button>
            <Button onClick={submit} disabled={!form.symbol || save.isPending}>
              {save.isPending ? "儲存中…" : editing ? "儲存修改" : "建立標的"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="代號">
              <Input
                value={form.symbol}
                onChange={(e) => set("symbol", e.target.value)}
                placeholder="2330 / VOO / US10Y"
              />
            </Field>
            <Field label="名稱">
              <Input
                value={form.name}
                onChange={(e) => set("name", e.target.value)}
                placeholder="台積電"
              />
            </Field>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <Field label="類型">
              <Select
                value={form.asset_type}
                onChange={(e) => set("asset_type", e.target.value)}
              >
                {meta?.asset_types.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="市場">
              <Select value={form.market} onChange={(e) => set("market", e.target.value)}>
                {meta?.markets.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="幣別">
              <Select value={form.currency} onChange={(e) => set("currency", e.target.value)}>
                {meta?.currencies.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </Field>
            {form.asset_type !== "cash" ? (
              <Field label="曝險幣別" hint="經濟曝險；留空表示同計價幣別。">
                <Select
                  value={form.exposure_currency}
                  onChange={(e) => set("exposure_currency", e.target.value)}
                >
                  <option value="">同計價幣別</option>
                  {meta?.currencies.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
          </div>

          {canSetAssetClass ? (
            <Field
              label="資產屬性"
              hint="用於總覽的資產配置，預設為股票。"
            >
              <Select
                value={form.asset_class}
                onChange={(e) => set("asset_class", e.target.value)}
              >
                {meta?.asset_classes.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}

          {isStockForm ? (
            <Field
              label="地區"
              hint="用於總覽的股票地區配置；留空表示依市場。"
            >
              <Select value={form.region} onChange={(e) => set("region", e.target.value)}>
                <option value="">依市場（{defaultRegionLabel}）</option>
                {meta?.regions.map((r) => (
                  <option key={r.value} value={r.value}>
                    {r.label}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}

          {form.asset_type === "bond" ? (
            <div className="rounded-xl border border-amber-100 bg-amber-50/50 p-4">
              <p className="mb-3 text-xs font-semibold text-amber-700">債券資訊</p>
              <div className="grid grid-cols-2 gap-3">
                <Field label="債券種類">
                  <Select value={form.bond_kind} onChange={(e) => {
                    const kind = e.target.value;
                    setForm((prev) => ({ ...prev, bond_kind: kind,
                      ...(kind === "zero_coupon" ? {
                        coupon_rate: "0", coupon_frequency: "", quote_convention: "percent",
                        face_value: prev.face_value || "1000", day_count: prev.day_count || "Act/360",
                      } : {}),
                    }));
                  }}>
                    <option value="">未分類</option>
                    <option value="zero_coupon">零息國庫券</option>
                    <option value="coupon">付息債券</option>
                  </Select>
                </Field>
                <Field label="報價方式" hint="舊資料請確認每單位面額；設定只影響輸入方式。">
                  <Select value={form.quote_convention} onChange={(e) => set("quote_convention", e.target.value)}>
                    <option value="">未設定（沿用實際單價）</option>
                    <option value="unit">每單位實際金額</option>
                    <option value="percent">面額百分比（100 = 平價）</option>
                  </Select>
                </Field>
                <Field label="CUSIP"><Input value={form.cusip} onChange={(e) => set("cusip", e.target.value)} maxLength={9} /></Field>
                <Field label="日數慣例"><Input value={form.day_count} onChange={(e) => set("day_count", e.target.value)} placeholder="Act/360" /></Field>
                <Field label="原始發行報價" hint="僅供參考，不作買入成本。"><Input type="number" step="any" value={form.issue_quote} onChange={(e) => set("issue_quote", e.target.value)} /></Field>
                <Field label="面額（每單位）">
                  <Input
                    type="number"
                    step="any"
                    value={form.face_value}
                    onChange={(e) => set("face_value", e.target.value)}
                    placeholder="1000"
                  />
                </Field>
                <Field label="票面利率 %">
                  <Input
                    type="number"
                    step="any"
                    value={form.coupon_rate}
                    disabled={form.bond_kind === "zero_coupon"}
                    onChange={(e) => set("coupon_rate", e.target.value)}
                    placeholder="4.5"
                  />
                </Field>
                <Field label="付息頻率（次/年）">
                  <Input
                    type="number"
                    step="1"
                    value={form.coupon_frequency}
                    disabled={form.bond_kind === "zero_coupon"}
                    onChange={(e) => set("coupon_frequency", e.target.value)}
                  />
                </Field>
                <Field label="到期日">
                  <Input
                    type="date"
                    value={form.maturity_date}
                    onChange={(e) => set("maturity_date", e.target.value)}
                  />
                </Field>
                <Field label="發行日">
                  <Input
                    type="date"
                    value={form.issue_date}
                    onChange={(e) => set("issue_date", e.target.value)}
                  />
                </Field>
                <Field label="信用評等">
                  <Input
                    value={form.credit_rating}
                    onChange={(e) => set("credit_rating", e.target.value)}
                    placeholder="AA+"
                  />
                </Field>
                <Field label="ISIN" className="col-span-2">
                  <Input
                    value={form.isin}
                    onChange={(e) => set("isin", e.target.value)}
                    placeholder="選填"
                  />
                </Field>
              </div>
            </div>
          ) : null}

          {form.asset_type === "cash" ? (
            <Field label="利率 %">
              <Input
                type="number"
                step="any"
                value={form.interest_rate}
                onChange={(e) => set("interest_rate", e.target.value)}
                placeholder="例：1.5"
              />
            </Field>
          ) : null}

          <Field label="交易所">
            <Input
              value={form.exchange}
              onChange={(e) => set("exchange", e.target.value)}
              placeholder="TWSE / NASDAQ（選填）"
            />
          </Field>
          <Field label="備註">
            <Textarea value={form.note} onChange={(e) => set("note", e.target.value)} placeholder="選填" />
          </Field>
          {save.error ? (
            <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
              {String(save.error.message)}
            </p>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
