import { useState } from "react";
import type { Holding } from "../lib/api";
import { useAccounts, useInstruments, useMeta } from "../lib/hooks";
import { fmtMoney, fmtNumber } from "../lib/format";
import { Button, Card, CardHeader, Modal } from "./ui";
import TransactionForm from "./TransactionForm";

export default function BondPositions({ holdings, asOf }: { holdings: Holding[]; asOf: string }) {
  const { data: instruments, error } = useInstruments();
  const { data: accounts } = useAccounts();
  const { data: meta } = useMeta();
  const [selected, setSelected] = useState<Holding | null>(null);
  const bonds = holdings.filter((h) => h.asset_type === "bond");
  if (!bonds.length) return null;
  const selectedInstrument = instruments?.find((i) => i.id === selected?.instrument_id);
  return (
    <Card className="mt-4">
      <CardHeader title="債券持倉與到期提醒" subtitle="未來 30 天到期及逾期未兌付會標示；到期收益未扣未來費稅。" />
      {error ? <p className="p-4 text-rose-600">無法載入債券資料：{error.message}</p> : null}
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="border-b text-left text-xs text-slate-500">
            {["標的／帳戶", "持有面額", "平均成本／目前報價", "市值／未實現損益", "到期日", "預計收回／到期損益", ""].map((s) => <th key={s} className="p-3">{s}</th>)}
          </tr></thead>
          <tbody>{bonds.map((h) => {
            const i = instruments?.find((item) => item.id === h.instrument_id);
            const face = i?.face_value;
            const nominal = face ? h.quantity * face : null;
            const days = i?.maturity_date ? Math.round((Date.parse(i.maturity_date) - Date.parse(asOf)) / 86400000) : null;
            return <tr key={`${h.account_id}-${h.instrument_id}`} className="border-b border-slate-100">
              <td className="p-3">{h.symbol}<p className="text-xs text-slate-500">{h.account_name}</p></td>
              <td className="p-3">{nominal == null ? "請設定每單位面額" : fmtMoney(nominal, h.currency, 2)}</td>
              <td className="p-3">{face ? `${fmtNumber(h.avg_cost / face * 100, 6)} / ${fmtNumber(h.price / face * 100, 6)}` : "—"}<p className="text-xs text-slate-500">每 100 面額{h.price_source === "cost" ? " · 以成本估值" : ""}</p></td>
              <td className="p-3">{fmtMoney(h.market_value, h.currency, 2)}<p className="text-xs">{fmtMoney(h.unrealized_pnl, h.currency, 2)}</p></td>
              <td className="p-3">{i?.maturity_date ?? "—"}<p className={days != null && days <= 30 ? "text-amber-700" : "text-slate-500"}>
                {days == null ? "" : days <= 0 ? "已到期，待兌付" : `${days} 天${days <= 30 ? " · 即將到期" : ""}`}
              </p></td>
              <td className="p-3">{nominal != null && i?.bond_kind === "zero_coupon" ? <>
                {fmtMoney(nominal, h.currency, 2)}<p className="text-xs">{fmtMoney(nominal - h.cost_basis, h.currency, 2)}</p>
              </> : "—"}</td>
              <td className="p-3">{i?.bond_kind === "zero_coupon" ? <Button
                disabled={!accounts || !meta || days == null || days > 0}
                onClick={() => setSelected(h)}>登錄兌付</Button> : null}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      <Modal open={Boolean(selected)} onClose={() => setSelected(null)} title="登錄到期兌付">
        {selected && selectedInstrument && accounts && instruments && meta ? <TransactionForm
          accounts={accounts} instruments={instruments} meta={meta} initialType="redeem"
          preset={{ account_id: selected.account_id, instrument_id: selected.instrument_id,
            quantity: selected.quantity, price: selectedInstrument.face_value ?? 0,
            trade_date: selectedInstrument.maturity_date ?? asOf }}
          onDone={() => setSelected(null)} onCancel={() => setSelected(null)}
        /> : null}
      </Modal>
    </Card>
  );
}
