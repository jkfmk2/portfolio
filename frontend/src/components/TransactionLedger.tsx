import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, Pencil, Plus, Trash2 } from "lucide-react";
import { deleteTransaction, type Transaction } from "../lib/api";
import {
  useAccounts,
  useInstruments,
  useMeta,
  useTransactions,
  useTransferGroup,
} from "../lib/hooks";
import { fmtDate, fmtMoney, fmtPrice, fmtQty } from "../lib/format";
import TransactionForm from "./TransactionForm";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Loading,
  Input,
  Modal,
  PageHeader,
  Select,
  cn,
} from "./ui";

const TONE: Record<string, string> = {
  buy: "buy",
  sell: "sell",
  redeem: "sell",
  dividend: "income",
  interest: "income",
  deposit: "move",
  withdraw: "move",
  transfer_in: "move",
  transfer_out: "move",
};

const PAGE_SIZE = 50;

export default function TransactionLedger({ accountId: scopedAccountId }: { accountId?: number }) {
  const scoped = scopedAccountId !== undefined;
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Transaction | null>(null);
  const [transferMode, setTransferMode] = useState(false);
  const [accountId, setAccountId] = useState("");
  const [instrumentId, setInstrumentId] = useState("");
  const [type, setType] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [page, setPage] = useState(0);
  const invalidDate = [start, end].some((date) => date && !/^(?!0000)\d{4}-\d{2}-\d{2}$/.test(date));
  const dateError = invalidDate ? "請輸入有效的日期（YYYY-MM-DD）。" :
    start && end && start > end ? "開始日期不可晚於結束日期。" : undefined;
  const filtered = Boolean(accountId || instrumentId || type || start || end);

  const accountQuery = useAccounts();
  const instrumentQuery = useInstruments();
  const metaQuery = useMeta();
  const { data: accounts } = accountQuery;
  const { data: instruments } = instrumentQuery;
  const { data: meta } = metaQuery;
  const lookups = [
    { label: "帳戶選單", query: accountQuery },
    { label: "標的選單", query: instrumentQuery },
    { label: "交易選項", query: metaQuery },
  ];
  const lookupFailed = lookups.some(({ query }) => Boolean(query.error));
  const formReady = Boolean(accounts?.length && instruments && meta && !lookupFailed);
  const lookupErrors = lookups.map(({ label, query }) => query.error ? (
    <ErrorBanner
      key={label}
      message={`無法載入${label}：${query.error.message}`}
      onRetry={() => { void query.refetch(); }}
      retrying={query.isFetching}
    />
  ) : null);
  const { data, isLoading, error, refetch, isFetching } = useTransactions({
    account_id: scopedAccountId ?? (accountId ? Number(accountId) : undefined),
    instrument_id: instrumentId ? Number(instrumentId) : undefined,
    type: type || undefined,
    start: start || undefined,
    end: end || undefined,
    limit: scoped ? PAGE_SIZE : 300,
    offset: scoped ? page * PAGE_SIZE : undefined,
  }, !dateError);
  const totalPages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));
  useEffect(() => {
    if (scoped && data && page >= totalPages) setPage(totalPages - 1);
  }, [scoped, data, page, totalPages]);
  const {
    data: transferGroup,
    isLoading: transferGroupLoading,
    error: transferGroupError,
    refetch: refetchTransferGroup,
    isFetching: transferGroupFetching,
  } = useTransferGroup(editing?.transfer_group_id ?? undefined);

  const transferOut = transferGroup?.items.find((item) => item.type === "transfer_out");
  const transferIn = transferGroup?.items.find((item) => item.type === "transfer_in");
  const waitingForTransferLegs = Boolean(
    editing?.transfer_group_id && (transferGroupLoading || !transferOut || !transferIn),
  );

  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: deleteTransaction,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
    },
  });

  const labels = useMemo(() => {
    const map = new Map<string, string>();
    meta?.transaction_types.forEach((t) => map.set(t.value, t.label));
    return map;
  }, [meta]);

  const onDelete = (txn: Transaction) => {
    const message = txn.transfer_group_id
      ? `刪除這筆轉帳會同時刪除配對的轉入與轉出兩筆交易？\n${txn.trade_date} ${labels.get(txn.type) ?? txn.type}`
      : `刪除這筆交易？\n${txn.trade_date} ${labels.get(txn.type) ?? txn.type} ${txn.instrument_symbol ?? ""}`;
    if (window.confirm(message)) {
      remove.mutate(txn.id);
    }
  };

  const openCreate = () => {
    setEditing(null);
    setTransferMode(false);
    setOpen(true);
  };

  const openTransfer = () => {
    setEditing(null);
    setTransferMode(true);
    setOpen(true);
  };

  const openEdit = (txn: Transaction) => {
    setEditing(txn);
    setTransferMode(false);
    setOpen(true);
  };

  const clearFilters = () => {
    setInstrumentId("");
    setType("");
    setStart("");
    setEnd("");
    setPage(0);
  };

  const actions = (
    <div className="flex flex-wrap gap-2">
      <Button variant="secondary" onClick={openTransfer} disabled={(accounts?.length ?? 0) < 2 || !formReady}>
        <ArrowLeftRight size={16} /> 轉帳
      </Button>
      <Button onClick={openCreate} disabled={!formReady}>
        <Plus size={16} /> 新增交易
      </Button>
    </div>
  );

  return (
    <div className={scoped ? "mt-4" : undefined} role={scoped ? "region" : undefined} aria-label={scoped ? "相關交易" : undefined}>
      {scoped ? (
        <Card className="mb-3">
          <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-800">相關交易</h2>
              <p className="mt-0.5 text-xs text-slate-400">包含以此帳戶為證券或資金帳戶的交易</p>
            </div>
            {actions}
          </div>
        </Card>
      ) : (
        <PageHeader title="交易紀錄" description="所有持倉與損益都由這裡的流水帳推算" action={actions} />
      )}

      {lookupErrors}
      {remove.isError && <ErrorBanner message={`無法刪除交易：${remove.error.message}`} />}

      {accounts && accounts.length === 0 ? (
        <Card>
          <EmptyState
            title="先建立一個帳戶"
            description="交易必須歸屬到某個證券或現金帳戶，請先到「帳戶」頁新增。"
          />
        </Card>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap gap-2">
            {!scoped && <Select
              aria-label="篩選帳戶"
              className="w-auto min-w-36"
              value={accountId}
              onChange={(e) => setAccountId(e.target.value)}
            >
              <option value="">所有帳戶</option>
              {accounts?.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>}
            <Select
              aria-label="篩選標的"
              className="w-auto min-w-48"
              value={instrumentId}
              onChange={(e) => { setInstrumentId(e.target.value); setPage(0); }}
            >
              <option value="">所有標的</option>
              {instruments?.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.label}
                </option>
              ))}
            </Select>
            <Select
              aria-label="篩選交易類型"
              className="w-auto min-w-32"
              value={type}
              onChange={(e) => { setType(e.target.value); setPage(0); }}
            >
              <option value="">所有類型</option>
              {meta?.transaction_types.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </Select>
            {scoped && <>
              <label className="flex items-center gap-1 text-xs text-slate-500">
                開始日期 <Input aria-label="開始日期" type="date" className="w-auto" value={start} onChange={(e) => { setStart(e.target.value); setPage(0); }} />
              </label>
              <label className="flex items-center gap-1 text-xs text-slate-500">
                結束日期 <Input aria-label="結束日期" type="date" className="w-auto" value={end} onChange={(e) => { setEnd(e.target.value); setPage(0); }} />
              </label>
              <Button variant="secondary" onClick={clearFilters} disabled={!filtered}>清除篩選</Button>
            </>}
            {data && !dateError ? (
              <span className="ml-auto self-center text-xs text-slate-400">
                共 {data.total} 筆
              </span>
            ) : null}
          </div>

          <Card>
            {dateError ? (
              <div className="p-4"><ErrorBanner message={dateError} /></div>
            ) : isLoading ? (
              <Loading />
            ) : error ? (
              <div className="p-4">
                <ErrorBanner message={error.message} onRetry={() => { void refetch(); }} retrying={isFetching} />
              </div>
            ) : !data || data.items.length === 0 ? (
              <EmptyState
                title={filtered ? "沒有符合條件的交易" : scoped ? "尚無相關交易" : "還沒有交易"}
                description={
                  filtered
                    ? "試試調整上方的篩選條件。"
                    : "點右上角「新增交易」，從第一筆入金或買入開始。"
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[1200px] text-sm">
                  <thead>
                    <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                      <th className="px-5 py-2.5 font-medium">日期</th>
                      <th className="px-3 py-2.5 font-medium">類型</th>
                      <th className="px-3 py-2.5 font-medium">帳戶</th>
                      <th className="px-3 py-2.5 font-medium">標的</th>
                      <th className="px-3 py-2.5 text-right font-medium">數量</th>
                      <th className="px-3 py-2.5 text-right font-medium">單價</th>
                      <th className="px-3 py-2.5 text-right font-medium">成交金額</th>
                      <th className="px-3 py-2.5 text-right font-medium">手續費</th>
                      <th className="px-3 py-2.5 text-right font-medium">稅費</th>
                      <th className="px-3 py-2.5 text-right font-medium">淨額</th>
                      <th className="w-20 min-w-20 px-3 py-2.5 font-medium">幣別</th>
                      <th className="sticky right-0 border-l border-slate-100 bg-white px-5 py-2.5" />
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-50">
                    {data.items.map((t) => (
                      <tr key={t.id} className="group hover:bg-slate-50/60">
                        <td className="tabular whitespace-nowrap px-5 py-3 text-slate-600">
                          {fmtDate(t.trade_date)}
                        </td>
                        <td className="px-3 py-3">
                          <Badge tone={TONE[t.type] ?? "neutral"}>
                            {labels.get(t.type) ?? t.type}
                          </Badge>
                        </td>
                        <td className="px-3 py-3 text-slate-600">
                          <div>{t.account_name}</div>
                          {t.cash_account_id ? (
                            <div className="mt-0.5 text-[11px] text-amber-600">
                              資金：{t.funding_account_name}
                            </div>
                          ) : null}
                        </td>
                        <td className="px-3 py-3">
                          {t.instrument_symbol ? (
                            <>
                              <span className="font-medium text-slate-700">
                                {t.instrument_symbol}
                              </span>
                              <span className="ml-1.5 text-xs text-slate-400">
                                {t.instrument_name}
                              </span>
                            </>
                          ) : (
                            <span className="text-slate-400">—</span>
                          )}
                        </td>
                        <td className="tabular px-3 py-3 text-right text-slate-600">
                          {t.quantity ? fmtQty(t.quantity) : "—"}
                        </td>
                        <td className="tabular px-3 py-3 text-right text-slate-600">
                          {t.price ? fmtPrice(t.price) : "—"}
                        </td>
                        <td className="tabular whitespace-nowrap px-3 py-3 text-right font-medium text-slate-800">
                          {fmtMoney(t.gross_amount, t.currency, 2)}
                        </td>
                        <td className="tabular whitespace-nowrap px-3 py-3 text-right text-slate-600">
                          {t.fee ? fmtMoney(t.fee, t.currency, 2) : "—"}
                        </td>
                        <td className="tabular whitespace-nowrap px-3 py-3 text-right text-slate-600">
                          {t.tax ? fmtMoney(t.tax, t.currency, 2) : "—"}
                        </td>
                        <td className="tabular whitespace-nowrap px-3 py-3 text-right">
                          {t.cash_flow === null ? (
                            <span className="text-slate-400">—</span>
                          ) : (
                            <span
                              className={
                                t.cash_flow > 0
                                  ? "font-medium text-emerald-600"
                                  : "font-medium text-slate-700"
                              }
                            >
                              {t.cash_flow > 0 ? "+" : ""}
                              {fmtMoney(t.cash_flow, t.currency, 2)}
                            </span>
                          )}
                        </td>
                        <td className="w-20 min-w-20 whitespace-nowrap px-3 py-3 text-xs text-slate-500">
                          {t.currency}
                        </td>
                        <td className="sticky right-0 border-l border-slate-100 bg-white px-5 py-3 text-right group-hover:bg-slate-50">
                          <div className="flex justify-end gap-1">
                            <button
                              disabled={!formReady}
                              onClick={() => openEdit(t)}
                              className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-100 hover:text-slate-700"
                              aria-label="編輯"
                            >
                              <Pencil size={15} />
                            </button>
                            <button
                              onClick={() => onDelete(t)} disabled={remove.isPending}
                              className={cn(
                                "rounded-lg p-1.5 text-slate-300 transition hover:bg-rose-50 hover:text-rose-600",
                              )}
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
            {scoped && data && !dateError && !error && (
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
                <span>第 {Math.min(page + 1, totalPages)} / {totalPages} 頁 · 共 {data.total} 筆</span>
                <div className="flex gap-2">
                  <Button size="sm" variant="secondary" disabled={page === 0 || isFetching} onClick={() => setPage((current) => current - 1)}>上一頁</Button>
                  <Button size="sm" variant="secondary" disabled={page + 1 >= totalPages || isFetching} onClick={() => setPage((current) => current + 1)}>下一頁</Button>
                </div>
              </div>
            )}
          </Card>
        </>
      )}

      <Modal
        open={open}
        title={
          editing
            ? editing.transfer_group_id
              ? "編輯轉帳（轉出與轉入）"
              : `編輯交易 #${editing.id}`
            : transferMode
              ? "新增轉帳"
              : "新增交易"
        }
        onClose={() => {
          setOpen(false);
          setEditing(null);
          setTransferMode(false);
        }}
        width="max-w-lg"
      >
        {lookupFailed ? lookupErrors : transferGroupError ? (
          <div className="p-4">
            <ErrorBanner message={transferGroupError.message} onRetry={() => { void refetchTransferGroup(); }} retrying={transferGroupFetching} />
          </div>
        ) : accounts && instruments && meta && !waitingForTransferLegs ? (
          <TransactionForm
            key={editing?.id ?? (transferMode ? "transfer" : "new")}
            accounts={accounts}
            instruments={instruments}
            meta={meta}
            initial={editing ?? undefined}
            initialType={transferMode ? "transfer" : undefined}
            defaultAccountId={scopedAccountId}
            transferOut={transferOut}
            transferIn={transferIn}
            onDone={() => {
              setOpen(false);
              setEditing(null);
              setTransferMode(false);
            }}
            onCancel={() => {
              setOpen(false);
              setEditing(null);
              setTransferMode(false);
            }}
          />
        ) : waitingForTransferLegs || !accounts || !instruments || !meta ? (
          <Loading />
        ) : null}
      </Modal>
    </div>
  );
}
