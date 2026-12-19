import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  createTransaction,
  createTransfer,
  updateTransfer,
  updateTransaction,
  type Account,
  type Instrument,
  type Meta,
  type Transaction,
  type TransferInput,
  type TxnType,
} from "../lib/api";
import { fmtMoney, todayISO } from "../lib/format";
import { Button, Field, Input, Select, Textarea } from "./ui";

const TRANSFER_TYPE = "transfer";
type FormType = TxnType | typeof TRANSFER_TYPE;
type SubmitPayload =
  | { kind: "transfer"; body: TransferInput }
  | { kind: "single"; body: Record<string, unknown> };

const NEEDS_INSTRUMENT = new Set(["buy", "sell", "redeem", "split", "dividend"]);
const NEEDS_UNITS = new Set(["buy", "sell", "redeem", "split"]);
const NEEDS_AMOUNT = new Set([
  "deposit",
  "withdraw",
  "transfer_in",
  "transfer_out",
  "fee",
  "tax",
  "dividend",
  "interest",
]);
const USES_FUNDING = new Set(["buy", "sell", "redeem", "dividend"]);

export type TradePreset = Pick<Transaction, "account_id" | "instrument_id" | "quantity" | "price" | "trade_date">;

export default function TransactionForm({
  accounts,
  instruments,
  meta,
  initial,
  initialType,
  defaultAccountId,
  preset,
  transferOut,
  transferIn,
  onDone,
  onCancel,
}: {
  accounts: Account[];
  instruments: Instrument[];
  meta: Meta;
  initial?: Transaction;
  initialType?: FormType;
  defaultAccountId?: number;
  preset?: TradePreset;
  transferOut?: Transaction;
  transferIn?: Transaction;
  onDone: () => void;
  onCancel: () => void;
}) {
  const queryClient = useQueryClient();
  const pairedTransfer = Boolean(transferOut && transferIn && transferOut.transfer_group_id);
  const formInitial = pairedTransfer ? transferOut : initial;
  const seed = formInitial ?? preset;
  const seedAccountId = seed?.account_id ?? defaultAccountId ?? accounts[0]?.id;
  const seedInstrument = instruments.find((i) => i.id === seed?.instrument_id);
  const seedPercent = formInitial?.type !== "split" && seedInstrument?.quote_convention === "percent" && seedInstrument.face_value;
  const [requestId] = useState(() => crypto.randomUUID());
  const transferGroupId = transferOut?.transfer_group_id ?? initial?.transfer_group_id;
  const [type, setType] = useState<FormType>(
    pairedTransfer ? TRANSFER_TYPE : (initial?.type ?? initialType ?? "buy"),
  );
  const [accountId, setAccountId] = useState(
    String(seedAccountId ?? ""),
  );
  const [toAccountId, setToAccountId] = useState(
    pairedTransfer
      ? String(transferIn?.account_id ?? "")
      : String(accounts.find((a) => a.id !== seedAccountId)?.id ?? ""),
  );
  const [cashAccountId, setCashAccountId] = useState(
    formInitial?.cash_account_id ? String(formInitial.cash_account_id) : "",
  );
  const [instrumentId, setInstrumentId] = useState(
    seed?.instrument_id ? String(seed.instrument_id) : "",
  );
  const [tradeDate, setTradeDate] = useState(seed?.trade_date?.slice(0, 10) ?? todayISO());
  const [quantity, setQuantity] = useState(seed?.quantity ? String(Number((seed.quantity * (seedPercent || 1)).toFixed(10))) : "");
  const [price, setPrice] = useState(seed?.price ? String(seed.price * (seedPercent ? 100 / seedPercent : 1)) : "");
  const [amount, setAmount] = useState(
    formInitial && NEEDS_AMOUNT.has(formInitial.type) && formInitial.gross_amount
      ? String(formInitial.gross_amount)
      : "",
  );
  const [fee, setFee] = useState(formInitial?.fee ? String(formInitial.fee) : "");
  const [tax, setTax] = useState(formInitial?.tax ? String(formInitial.tax) : "");
  const [toAmount, setToAmount] = useState(
    pairedTransfer && transferOut?.currency !== transferIn?.currency
      ? String(transferIn?.gross_amount ?? "")
      : "",
  );
  const [currency, setCurrency] = useState(formInitial?.currency ?? "TWD");
  const [note, setNote] = useState(formInitial?.note ?? "");
  const [formError, setFormError] = useState("");

  const account = useMemo(
    () => accounts.find((a) => String(a.id) === accountId),
    [accounts, accountId],
  );
  const toAccount = useMemo(
    () => accounts.find((a) => String(a.id) === toAccountId),
    [accounts, toAccountId],
  );
  const cashAccount = useMemo(
    () => accounts.find((a) => String(a.id) === cashAccountId),
    [accounts, cashAccountId],
  );
  const instrument = useMemo(
    () => instruments.find((i) => String(i.id) === instrumentId),
    [instruments, instrumentId],
  );

  const isTransfer = type === TRANSFER_TYPE;
  const percentBond = instrument?.asset_type === "bond" && instrument.quote_convention === "percent" && type !== "split";

  useEffect(() => {
    if (type === "redeem" && instrument) {
      setPrice(percentBond ? "100" : String(instrument.face_value ?? ""));
    }
  }, [type, instrument, percentBond]);
  const crossCurrency = Boolean(account && toAccount && account.currency !== toAccount.currency);
  const showInstrument = NEEDS_INSTRUMENT.has(type);
  const showUnits = NEEDS_UNITS.has(type);
  const showAmount = NEEDS_AMOUNT.has(type);
  const showFunding = USES_FUNDING.has(type);
  const showFees =
    type !== "split" && !isTransfer && type !== "transfer_in" && type !== "transfer_out";
  const isPairedTransfer = pairedTransfer || Boolean(initial?.transfer_group_id);

  useEffect(() => {
    if (showInstrument && instrument) setCurrency(instrument.currency);
    else if (account) setCurrency(account.currency);
  }, [instrument, account, showInstrument]);

  const mutation = useMutation<
    Transaction | { transactions: Transaction[] },
    Error,
    SubmitPayload
  >({
    mutationFn: (payload: SubmitPayload) => {
      if (payload.kind === "transfer") {
        return transferGroupId
          ? updateTransfer(transferGroupId, payload.body)
          : createTransfer(payload.body);
      }
      return initial
        ? updateTransaction(initial.id, payload.body)
        : createTransaction(payload.body);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["summary"] });
      queryClient.invalidateQueries({ queryKey: ["transactions"] });
      queryClient.invalidateQueries({ queryKey: ["report"] });
      onDone();
    },
  });

  const submit = () => {
    setFormError("");

    if (isTransfer) {
      if (!account || !toAccount) {
        setFormError("請選擇轉出與轉入帳戶");
        return;
      }
      if (account.id === toAccount.id) {
        setFormError("轉出與轉入必須是不同帳戶");
        return;
      }
      const outbound = Number(amount || 0);
      if (!(outbound > 0)) {
        setFormError("請輸入大於 0 的轉出金額");
        return;
      }
      const inbound = crossCurrency ? Number(toAmount || 0) : outbound;
      if (!(inbound > 0)) {
        setFormError(`請輸入大於 0 的轉入金額（${toAccount.currency}）`);
        return;
      }

      const body: TransferInput = {
        from_account_id: account.id,
        to_account_id: toAccount.id,
        trade_date: tradeDate,
        amount: outbound,
        note: note || null,
      };
      if (crossCurrency) body.to_amount = inbound;
      mutation.mutate({ kind: "transfer", body });
      return;
    }

    const payload: Record<string, unknown> = {
      account_id: Number(accountId),
      cash_account_id: showFunding && cashAccountId ? Number(cashAccountId) : null,
      instrument_id: showInstrument && instrumentId ? Number(instrumentId) : null,
      type,
      trade_date: tradeDate,
      quantity: showUnits ? Number(quantity || 0) : 0,
      price: showUnits && type !== "split" ? Number(price || 0) : 0,
      fee: showFees ? Number(fee || 0) : 0,
      tax: showFees ? Number(tax || 0) : 0,
      currency,
      note: note || null,
    };
    // Leaving gross_amount out for trades lets the API recompute it from
    // quantity × price (also when editing).
    if (showAmount) payload.gross_amount = Number(amount || 0);
    if (percentBond && showUnits) {
      delete payload.quantity;
      delete payload.price;
      payload.nominal_amount = quantity;
      payload.bond_quote = price;
    }
    if (type === "redeem" && !initial) payload.external_id = requestId;
    mutation.mutate({ kind: "single", body: payload });
  };

  const computedGross =
    showAmount
      ? Number(amount || 0)
      : showUnits && quantity && price
        ? Number(quantity) * Number(price) / (percentBond ? 100 : 1)
        : null;

  const net = (() => {
    if (type === "split") return null;
    const gross = computedGross ?? 0;
    const f = Number(fee || 0);
    const t = Number(tax || 0);
    if (type === "buy") return -(gross + f + t);
    if (["sell", "redeem", "dividend", "interest", "deposit", "transfer_in"].includes(type)) {
      return gross - f - t;
    }
    if (["withdraw", "transfer_out", "fee", "tax"].includes(type)) {
      return -(gross + f + t);
    }
    return null;
  })();

  const currencyMismatch =
    showFunding && cashAccount && cashAccount.currency !== currency ? cashAccount : null;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <Field label="交易類型">
          <Select
            value={type}
            disabled={isPairedTransfer}
            onChange={(e) => { setType(e.target.value as FormType); setQuantity(""); setPrice(""); }}
          >
            {!initial || isTransfer ? (
              <option value={TRANSFER_TYPE}>轉帳（自動建立兩筆）</option>
            ) : null}
            {meta.transaction_types.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label={isTransfer ? "轉出帳戶" : showFunding ? "證券帳戶" : "帳戶"}>
          <Select value={accountId} onChange={(e) => setAccountId(e.target.value)}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}（{a.currency}）
              </option>
            ))}
          </Select>
        </Field>
      </div>

      {isPairedTransfer ? (
        <div className="rounded-xl bg-amber-50 px-4 py-3 text-xs text-amber-700">
          <p className="font-medium">
            {pairedTransfer
              ? "已同時帶出轉出與轉入兩筆，可一次修改並一起儲存。"
              : "這筆是轉帳的一部分，修改會同步到配對的另一筆。"}
          </p>
          <p className="mt-1">
            {pairedTransfer
              ? "兩邊帳戶、金額、日期與備註都在同一張表單；儲存後兩筆會一起更新。"
              : "日期與備註一定同步；同幣別轉帳連金額一起同步，跨幣別則各自保留轉入金額。刪除時兩筆會一起刪除。"}
          </p>
        </div>
      ) : null}

      {isTransfer ? (
        <Field
          label="轉入帳戶"
          hint={
            pairedTransfer
              ? "兩筆帳戶與金額都可在此修改。"
              : "兩筆交易會使用同一天與同一份備註。"
          }
        >
          <Select value={toAccountId} onChange={(e) => setToAccountId(e.target.value)}>
            <option value="">— 選擇帳戶 —</option>
            {accounts
              .filter((a) => a.id !== Number(accountId))
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}（{a.currency}）
                </option>
              ))}
          </Select>
        </Field>
      ) : null}

      {showFunding ? (
        <Field label="資金帳戶" hint="選填；留空表示與證券帳戶相同。">
          <Select value={cashAccountId} onChange={(e) => setCashAccountId(e.target.value)}>
            <option value="">同證券帳戶</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}（{a.currency}）
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      {currencyMismatch ? (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-xs text-amber-700">
          資金帳戶是 {currencyMismatch.currency}，交易幣別是 {currency}。現金會以交易幣別記在
          資金帳戶，不會自動換匯；需要換匯時請另外記錄轉出／轉入。
        </p>
      ) : null}

      <div className="grid grid-cols-2 gap-3">
        <Field label="日期">
          <Input type="date" value={tradeDate} onChange={(e) => setTradeDate(e.target.value)} />
        </Field>
        <Field label="幣別">
          {isTransfer ? (
            <p className="py-2 text-sm text-slate-600">
              {account?.currency ?? "—"} → {toAccount?.currency ?? "—"}
            </p>
          ) : (
            <Select value={currency} onChange={(e) => setCurrency(e.target.value)}>
              {Array.from(new Set([...meta.currencies, currency])).map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>

      {showInstrument ? (
        <Field label="標的" hint="股票、ETF、債券皆可，留空則建立無標的的現金收益">
          <Select value={instrumentId} onChange={(e) => { setInstrumentId(e.target.value); setQuantity(""); setPrice(""); }}>
            <option value="">— 選擇標的 —</option>
            {instruments.filter((i) => type !== "redeem" || i.bond_kind === "zero_coupon").map((i) => (
              <option key={i.id} value={i.id}>
                {i.symbol} · {i.name}（{i.currency}）
              </option>
            ))}
          </Select>
        </Field>
      ) : null}

      {showUnits ? (
        <div className="grid grid-cols-2 gap-3">
          <Field label={type === "split" ? "增減股數" : percentBond ? "交易總面額" : "數量"}
            hint={type === "split" ? "正數增加股數，負數表示反向分割減少股數；不可為零。" : undefined}>
            <Input
              type="number"
              inputMode="decimal"
              step="any"
              placeholder="0"
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
          </Field>
          {type !== "split" ? <Field label={percentBond ? "成交報價（每 100 面額）" : "成交單價"}>
            <Input
              type="number"
              inputMode="decimal"
              step="any"
              placeholder="0"
              value={price}
              disabled={type === "redeem"}
              onChange={(e) => setPrice(e.target.value)}
            />
          </Field> : null}
        </div>
      ) : null}

      {showAmount || isTransfer ? (
        <Field label={isTransfer ? `轉出金額（${account?.currency ?? ""}）` : "金額"}>
          <Input
            type="number"
            inputMode="decimal"
            step="any"
            placeholder="0"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </Field>
      ) : null}

      {isTransfer && crossCurrency ? (
        <Field
          label={`轉入金額（${toAccount?.currency ?? ""}）`}
          hint="跨幣別轉帳需填入換匯後實際計入轉入帳戶的金額。"
        >
          <Input
            type="number"
            inputMode="decimal"
            step="any"
            placeholder="0"
            value={toAmount}
            onChange={(e) => setToAmount(e.target.value)}
          />
        </Field>
      ) : null}

      {isTransfer ? (
        <div className="rounded-xl bg-slate-50 px-4 py-3 text-xs text-slate-500">
          <p className="font-medium text-slate-700">
            {pairedTransfer
              ? "儲存後會同時更新「轉出」與「轉入」兩筆交易。"
              : "會同時建立「轉出」與「轉入」兩筆交易。"}
          </p>
          <p className="mt-1">
            轉帳屬帳戶間資金調度，不計入 IRR 外部現金流；單筆轉出或轉入請勿分開新增。
          </p>
        </div>
      ) : null}

      {showFees ? (
        <div className="grid grid-cols-2 gap-3">
          <Field label="手續費" hint="可填負數記錄折讓或沖銷。">
            <Input
              type="number"
              inputMode="decimal"
              step="any"
              placeholder="0"
              value={fee}
              onChange={(e) => setFee(e.target.value)}
            />
          </Field>
          <Field label="稅費" hint="可填負數記錄退稅或沖銷。">
            <Input
              type="number"
              inputMode="decimal"
              step="any"
              placeholder="0"
              value={tax}
              onChange={(e) => setTax(e.target.value)}
            />
          </Field>
        </div>
      ) : null}

      {isTransfer ? (
        <div className="space-y-1.5 rounded-xl bg-slate-50 px-4 py-3 text-sm text-slate-500">
          <div>
            轉出
            <span className="tabular float-right font-medium text-slate-700">
              −{fmtMoney(Number(amount || 0), account?.currency ?? "TWD", 2)}
            </span>
          </div>
          <div>
            轉入
            <span className="tabular float-right font-medium text-slate-700">
              +{fmtMoney(crossCurrency ? Number(toAmount || 0) : Number(amount || 0), toAccount?.currency ?? "TWD", 2)}
            </span>
          </div>
        </div>
      ) : computedGross !== null || net !== null ? (
        <div className="space-y-1.5 rounded-xl bg-slate-50 px-4 py-3 text-sm text-slate-500">
          {computedGross !== null ? (
            <div>
              {showUnits ? "成交金額（未含費用）" : "金額"}
              <span className="tabular float-right font-medium text-slate-700">
                {fmtMoney(computedGross, currency, 2)}
              </span>
            </div>
          ) : null}
          {net !== null ? (
            <div>
              預估淨收付
              <span className="tabular float-right font-semibold text-slate-900">
                {net > 0 ? "+" : ""}
                {fmtMoney(net, currency, 2)}
              </span>
            </div>
          ) : null}
        </div>
      ) : null}

      <Field label="備註">
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="選填" />
      </Field>

      {formError ? (
        <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">{formError}</p>
      ) : null}
      {mutation.error ? (
        <p className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-600">
          {String(mutation.error.message)}
        </p>
      ) : null}

      <div className="flex justify-end gap-2 pt-1">
        <Button variant="secondary" onClick={onCancel} type="button">
          取消
        </Button>
        <Button
          onClick={submit}
          disabled={mutation.isPending || !accountId || (isTransfer && !toAccountId)}
        >
          {mutation.isPending
            ? "儲存中…"
            : initial
              ? "儲存修改"
              : isTransfer
                ? "建立轉帳"
                : "新增交易"}
        </Button>
      </div>
    </div>
  );
}
