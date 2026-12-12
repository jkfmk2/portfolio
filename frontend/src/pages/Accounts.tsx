import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ChevronRight, Pencil, Plus, Trash2, Wallet } from "lucide-react";
import {
  createAccount,
  deleteAccount,
  updateAccount,
  type Account,
  type AccountType,
} from "../lib/api";
import { useAccounts, useMeta, useSummary } from "../lib/hooks";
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

const ACCOUNT_TONE: Record<AccountType, string> = {
  broker: "stock",
  bank: "cash",
  cash: "bond",
};

const EMPTY = {
  name: "",
  broker: "",
  account_type: "broker" as AccountType,
  currency: "TWD",
  note: "",
  is_active: true,
};

type FormState = typeof EMPTY;

function toForm(a: Account): FormState {
  return {
    name: a.name,
    broker: a.broker ?? "",
    account_type: a.account_type,
    currency: a.currency,
    note: a.note ?? "",
    is_active: a.is_active,
  };
}

export default function Accounts() {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Account | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY);
  const navigate = useNavigate();
  const { data: accounts, isLoading, error, refetch, isFetching } = useAccounts();
  const { data: meta } = useMeta();
  const { data: summary } = useSummary();
  const queryClient = useQueryClient();

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["accounts"] });
    queryClient.invalidateQueries({ queryKey: ["transactions"] });
    queryClient.invalidateQueries({ queryKey: ["summary"] });
    queryClient.invalidateQueries({ queryKey: ["report"] });
  };

  const save = useMutation({
    mutationFn: ({ id, payload }: { id?: number; payload: Partial<Account> }) =>
      id ? updateAccount(id, payload) : createAccount(payload),
    onSuccess: () => {
      invalidate();
      setOpen(false);
      setEditing(null);
      setForm(EMPTY);
    },
  });

  const remove = useMutation({
    mutationFn: deleteAccount,
    onSuccess: invalidate,
    onError: (err: Error) => {
      window.alert(
        err.message === "account_has_transactions"
          ? "此帳戶已有交易紀錄，無法刪除。"
          : `刪除失敗：${err.message}`,
      );
    },
  });

  const balanceFor = (account: Account) =>
    summary?.cash_positions
      .filter((p) => p.account_id === account.id)
      .reduce((sum, p) => sum + p.amount, 0) ?? 0;

  const submit = () => {
    save.mutate({
      id: editing?.id,
      payload: {
        name: form.name,
        broker: form.broker || null,
        account_type: form.account_type,
        currency: form.currency,
        note: form.note || null,
        is_active: form.is_active,
      },
    });
  };

  const openCreate = () => {
    setEditing(null);
    setForm(EMPTY);
    setOpen(true);
  };

  const openEdit = (a: Account) => {
    setEditing(a);
    setForm(toForm(a));
    setOpen(true);
  };

  return (
    <div>
      <PageHeader
        title="帳戶"
        description="證券戶、銀行戶與現金錢包，現金餘額由交易推算；點選任一列查看該帳戶持倉"
        action={
          <Button onClick={openCreate}>
            <Plus size={16} /> 新增帳戶
          </Button>
        }
      />

      <Card>
        {isLoading ? (
          <Loading />
        ) : error ? (
          <ErrorBanner message={`無法載入帳戶：${error.message}`} onRetry={() => { void refetch(); }} retrying={isFetching} />
        ) : !accounts || accounts.length === 0 ? (
          <EmptyState
            title="還沒有帳戶"
            description="建立第一個證券或現金帳戶，才能開始記錄交易。"
            action={
              <Button onClick={openCreate}>
                <Plus size={16} /> 新增帳戶
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-sm">
              <thead>
                <tr className="border-b border-slate-100 text-left text-[11px] uppercase tracking-wide text-slate-400">
                  <th className="px-5 py-2.5 font-medium">帳戶</th>
                  <th className="px-3 py-2.5 font-medium">類型</th>
                  <th className="px-3 py-2.5 font-medium">券商 / 銀行</th>
                  <th className="px-3 py-2.5 font-medium">幣別</th>
                  <th className="px-3 py-2.5 text-right font-medium">現金餘額</th>
                  <th className="px-5 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-50">
                {accounts.map((a) => (
                  <tr
                    key={a.id}
                    onClick={() => navigate(`/accounts/${a.id}`)}
                    className="cursor-pointer hover:bg-slate-50/60"
                  >
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
                          <Wallet size={15} />
                        </span>
                        <div>
                          <p className="font-medium text-slate-800">{a.name}</p>
                          {a.note ? (
                            <p className="text-[11px] text-slate-400">{a.note}</p>
                          ) : null}
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3">
                      <Badge tone={ACCOUNT_TONE[a.account_type]}>
                        {meta?.account_types.find((t) => t.value === a.account_type)?.label ??
                          a.account_type}
                      </Badge>
                    </td>
                    <td className="px-3 py-3 text-slate-600">{a.broker || "—"}</td>
                    <td className="px-3 py-3 text-slate-600">{a.currency}</td>
                    <td className="tabular px-3 py-3 text-right font-medium text-slate-800">
                      {fmtMoney(balanceFor(a), a.currency, 2)}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            openEdit(a);
                          }}
                          className="rounded-lg p-1.5 text-slate-300 transition hover:bg-slate-100 hover:text-slate-700"
                          aria-label="編輯"
                        >
                          <Pencil size={15} />
                        </button>
                        <ChevronRight size={15} className="text-slate-300" />
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            if (window.confirm(`刪除帳戶「${a.name}」？`)) remove.mutate(a.id);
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
        title={editing ? `編輯帳戶 ${editing.name}` : "新增帳戶"}
        description={
          editing ? "修改帳戶基本資料；既有交易紀錄不會被改寫。" : undefined
        }
        onClose={() => setOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>
              取消
            </Button>
            <Button onClick={submit} disabled={!form.name || save.isPending}>
              {save.isPending ? "儲存中…" : editing ? "儲存修改" : "建立帳戶"}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="帳戶名稱">
            <Input
              value={form.name}
              onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
              placeholder="例：玉山證券"
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="類型">
              <Select
                value={form.account_type}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    account_type: e.target.value as AccountType,
                  }))
                }
              >
                {meta?.account_types.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="幣別">
              <Select
                value={form.currency}
                onChange={(e) => setForm((prev) => ({ ...prev, currency: e.target.value }))}
              >
                {meta?.currencies.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
          <Field label="券商 / 銀行">
            <Input
              value={form.broker}
              onChange={(e) => setForm((prev) => ({ ...prev, broker: e.target.value }))}
              placeholder="選填"
            />
          </Field>
          <Field label="備註">
            <Textarea
              value={form.note}
              onChange={(e) => setForm((prev) => ({ ...prev, note: e.target.value }))}
              placeholder="選填"
            />
          </Field>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input
              type="checkbox"
              checked={form.is_active}
              onChange={(e) =>
                setForm((prev) => ({ ...prev, is_active: e.target.checked }))
              }
              className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            啟用中
          </label>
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
