"""Portfolio valuation built from the transaction ledger.

Design notes
------------
* Positions are never stored. They are recomputed from transactions so the
  ledger stays the single source of truth.
* Cost basis uses the moving-average method (common for TW brokers). Bonds and
  stocks share the same logic; a bond's ``quantity`` is the number of bond
  units and ``price`` is the clean price per unit.
* A transaction has a holding account (``account_id``) and an optional funding
  account (``cash_account_id``). Cash movements use the funding account while
  positions stay in the holding account.
* Passing ``account_id`` scopes the whole valuation to one account.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import or_

from ..extensions import db
from ..models import (
    ASSET_CLASS_LABELS,
    ASSET_LABELS,
    REGION_LABELS,
    Account,
    FxRate,
    Instrument,
    Price,
    Transaction,
    instrument_asset_class,
    instrument_exposure_currency,
    instrument_region,
)
from .cashflow import CASH_INCOME, cash_flow, funding_account_id, gross_amount
from .positions import apply_txn, new_state


def _f(value) -> float:
    return float(value or 0)


class ValuationIndex:
    """Snapshot of the tables :func:`build_portfolio` reads.

    Bulk valuation (the net-worth history) loads prices, FX rates, instruments
    and transactions once, then calls ``build_portfolio`` for many dates with
    this index. The valuation formulas stay in ``build_portfolio`` so the chart
    cannot drift away from the dashboard.
    """

    def __init__(self, end: date):
        self.transactions = (
            Transaction.query.filter(Transaction.trade_date <= end)
            .order_by(Transaction.trade_date.asc(), Transaction.id.asc())
            .all()
        )
        self.accounts = {account.id: account for account in Account.query.all()}
        self.instruments = {instrument.id: instrument for instrument in Instrument.query.all()}

        self._price_dates: dict[int, list[date]] = defaultdict(list)
        self._price_rows: dict[int, list[tuple[object, str]]] = defaultdict(list)
        rows = (
            db.session.query(Price.instrument_id, Price.date, Price.close, Price.source)
            .filter(Price.date <= end)
            .order_by(Price.instrument_id.asc(), Price.date.asc())
            .all()
        )
        for instrument_id, day, close, source in rows:
            self._price_dates[instrument_id].append(day)
            self._price_rows[instrument_id].append((close, source or "manual"))

        self._fx_dates: dict[tuple[str, str], list[date]] = defaultdict(list)
        self._fx_rates: dict[tuple[str, str], list[object]] = defaultdict(list)
        rows = (
            db.session.query(
                FxRate.base_currency,
                FxRate.quote_currency,
                FxRate.date,
                FxRate.rate,
            )
            .filter(FxRate.date <= end)
            .order_by(
                FxRate.base_currency.asc(),
                FxRate.quote_currency.asc(),
                FxRate.date.asc(),
            )
            .all()
        )
        for base, quote, day, rate in rows:
            key = (base.upper(), quote.upper())
            self._fx_dates[key].append(day)
            self._fx_rates[key].append(rate)

    def price(self, instrument_id: int, on_date: date) -> tuple[date, object, str] | None:
        dates = self._price_dates.get(instrument_id)
        if not dates:
            return None
        index = bisect_right(dates, on_date) - 1
        if index < 0:
            return None
        close, source = self._price_rows[instrument_id][index]
        return dates[index], close, source

    def fx_rate(self, from_currency: str, to_currency: str, on_date: date) -> float | None:
        if not from_currency or not to_currency:
            return None
        if from_currency == to_currency:
            return 1.0
        direct = self._rate((from_currency.upper(), to_currency.upper()), on_date)
        if direct and direct > 0:
            return direct
        inverse = self._rate((to_currency.upper(), from_currency.upper()), on_date)
        if inverse and inverse > 0:
            return 1.0 / inverse
        return None

    def _rate(self, key: tuple[str, str], on_date: date) -> float | None:
        dates = self._fx_dates.get(key)
        if not dates:
            return None
        index = bisect_right(dates, on_date) - 1
        if index < 0:
            return None
        return _f(self._fx_rates[key][index])


def get_fx_rate(from_currency: str, to_currency: str, on_date: date) -> float | None:
    """Return how many ``to_currency`` units one ``from_currency`` unit buys."""
    if not from_currency or not to_currency:
        return None
    if from_currency == to_currency:
        return 1.0

    direct = (
        FxRate.query.filter(
            FxRate.base_currency == from_currency,
            FxRate.quote_currency == to_currency,
            FxRate.date <= on_date,
        )
        .order_by(FxRate.date.desc())
        .first()
    )
    if direct and _f(direct.rate) > 0:
        return _f(direct.rate)

    inverse = (
        FxRate.query.filter(
            FxRate.base_currency == to_currency,
            FxRate.quote_currency == from_currency,
            FxRate.date <= on_date,
        )
        .order_by(FxRate.date.desc())
        .first()
    )
    if inverse and _f(inverse.rate) > 0:
        return 1.0 / _f(inverse.rate)
    return None


def latest_price(instrument_id: int, on_date: date) -> Price | None:
    return (
        Price.query.filter(Price.instrument_id == instrument_id, Price.date <= on_date)
        .order_by(Price.date.desc())
        .first()
    )


_AGG_COPY_FIELDS = (
    "instrument_id",
    "symbol",
    "name",
    "asset_type",
    "asset_label",
    "asset_class",
    "asset_class_label",
    "market",
    "currency",
    "exposure_currency",
    "region",
    "region_label",
    "price",
    "price_date",
    "price_source",
    "fx_rate",
)
_AGG_SUM_FIELDS = (
    "quantity",
    "market_value",
    "cost_basis",
    "unrealized_pnl",
    "realized_pnl",
    "income",
    "market_value_base",
    "cost_basis_base",
    "unrealized_pnl_base",
    "realized_pnl_base",
    "income_base",
)


def _aggregate_holdings(holdings: list[dict], total_value: float) -> list[dict]:
    """Collapse per-account positions of the same instrument into one row.

    The dashboard shows one line per symbol, so quantities and amounts are
    summed while the average cost is weighted by quantity. The unaggregated
    ``holdings`` list stays available for account-level views.
    """
    groups: dict[int, dict] = {}
    for holding in holdings:
        aggregate = groups.get(holding["instrument_id"])
        if aggregate is None:
            aggregate = {key: holding[key] for key in _AGG_COPY_FIELDS}
            aggregate.update({key: 0.0 for key in _AGG_SUM_FIELDS})
            aggregate["_cost_times_quantity"] = 0.0
            aggregate["account_ids"] = []
            aggregate["account_names"] = []
            groups[holding["instrument_id"]] = aggregate
        for key in _AGG_SUM_FIELDS:
            aggregate[key] += holding[key]
        aggregate["_cost_times_quantity"] += holding["avg_cost"] * holding["quantity"]
        aggregate["account_ids"].append(holding["account_id"])
        aggregate["account_names"].append(holding["account_name"] or "—")

    aggregated = []
    for aggregate in groups.values():
        total_quantity = aggregate["quantity"]
        avg_cost = (
            aggregate.pop("_cost_times_quantity") / total_quantity
            if total_quantity
            else 0.0
        )
        for key in _AGG_SUM_FIELDS:
            aggregate[key] = round(aggregate[key], 6 if key == "quantity" else 2)
        aggregate["avg_cost"] = round(avg_cost, 6)
        cost_basis = aggregate["cost_basis"]
        aggregate["unrealized_pnl_pct"] = (
            round(aggregate["unrealized_pnl"] / cost_basis * 100, 2) if cost_basis else 0.0
        )
        aggregate["weight_pct"] = (
            round(aggregate["market_value_base"] / total_value * 100, 2) if total_value else 0.0
        )
        aggregate["account_count"] = len(aggregate["account_ids"])
        aggregated.append(aggregate)

    aggregated.sort(key=lambda h: h["market_value_base"], reverse=True)
    return aggregated


def build_portfolio(
    as_of: date,
    base_currency: str,
    account_id: int | None = None,
    indexes: ValuationIndex | None = None,
) -> dict:
    """Value the ledger on ``as_of``; ``indexes`` avoids repeated DB reads."""
    warnings: list[str] = []

    if indexes is not None:
        txns = [
            txn
            for txn in indexes.transactions
            if txn.trade_date <= as_of
            and (
                account_id is None
                or txn.account_id == account_id
                or txn.cash_account_id == account_id
            )
        ]
    else:
        query = Transaction.query.filter(Transaction.trade_date <= as_of)
        if account_id is not None:
            query = query.filter(
                or_(
                    Transaction.account_id == account_id,
                    Transaction.cash_account_id == account_id,
                )
            )
        txns = query.order_by(Transaction.trade_date.asc(), Transaction.id.asc()).all()

    fx_lookup = indexes.fx_rate if indexes is not None else get_fx_rate

    def price_on(instrument_id: int):
        if indexes is not None:
            return indexes.price(instrument_id, as_of)
        row = latest_price(instrument_id, as_of)
        if row is None:
            return None
        return row.date, row.close, row.source or "manual"

    states: dict[tuple[int, int], dict] = {}
    cash: dict[tuple[int, str], float] = defaultdict(float)
    income_base = 0.0
    income_by_currency: dict[str, float] = defaultdict(float)

    for txn in txns:
        flow = cash_flow(txn)
        funding_id = funding_account_id(txn)
        if flow and (account_id is None or funding_id == account_id):
            amount, currency = flow
            cash[(funding_id, currency)] += amount

        if txn.instrument_id is None:
            if txn.type in CASH_INCOME and (
                account_id is None or txn.account_id == account_id
            ):
                income_currency = txn.currency or base_currency
                fx = fx_lookup(income_currency, base_currency, as_of)
                if fx is None:
                    warnings.append(
                        f"缺少 {income_currency}/{base_currency} 匯率，暫以 1 換算"
                    )
                    fx = 1.0
                income = gross_amount(txn)
                income_base += income * fx
                income_by_currency[income_currency] += income
            continue
        if account_id is not None and txn.account_id != account_id:
            continue

        currency = txn.currency or base_currency
        state = states.setdefault(
            (txn.account_id, txn.instrument_id), new_state(currency)
        )
        sale = apply_txn(state, txn)
        if sale and sale["oversold"]:
            warnings.append(
                f"交易 #{txn.id} 賣出 {sale['requested_quantity']:g} "
                f"超過持倉 {sale['held_quantity']:g}，已以持倉量計算"
            )

    if indexes is not None:
        accounts = indexes.accounts
        instruments = indexes.instruments
    else:
        accounts = {a.id: a for a in Account.query.all()}
        instruments = None
    holdings: list[dict] = []
    securities_value = 0.0
    cost_basis_base = 0.0
    unrealized_base = 0.0
    realized_base = 0.0
    securities_by_currency: dict[str, float] = defaultdict(float)
    cost_basis_by_currency: dict[str, float] = defaultdict(float)
    unrealized_by_currency: dict[str, float] = defaultdict(float)
    realized_by_currency: dict[str, float] = defaultdict(float)
    cash_by_currency: dict[str, float] = defaultdict(float)

    for (holding_account_id, instrument_id), state in states.items():
        instrument = (
            instruments.get(instrument_id)
            if instruments is not None
            else db.session.get(Instrument, instrument_id)
        )
        if instrument is None:
            continue

        quantity = state["quantity"]
        realized = state["realized"]
        income = state["income"]
        if quantity <= 0 and not realized and not income:
            continue

        currency = instrument.currency
        fx = fx_lookup(currency, base_currency, as_of)
        if fx is None:
            warnings.append(f"缺少 {currency}/{base_currency} 匯率，暫以 1 換算")
            fx = 1.0

        # Realized P&L and income belong to the account even after the position
        # is fully closed, so they are accumulated before the quantity check.
        realized_base += realized * fx
        income_base += income * fx
        realized_by_currency[currency] += realized
        income_by_currency[currency] += income

        if quantity <= 0:
            continue

        price_row = price_on(instrument_id)
        if price_row is not None:
            close_day, close, source = price_row
            price = _f(close)
            price_date = close_day.isoformat()
            price_source = source
        else:
            price = state["avg_cost"]
            price_date = None
            price_source = "cost"
            warnings.append(f"{instrument.symbol} 尚無價格，暫以平均成本估值")

        account = accounts.get(holding_account_id)
        market_value = quantity * price
        cost_basis = quantity * state["avg_cost"]
        unrealized = market_value - cost_basis
        securities_by_currency[currency] += market_value
        cost_basis_by_currency[currency] += cost_basis
        unrealized_by_currency[currency] += unrealized

        asset_class = instrument_asset_class(instrument)
        exposure_currency = instrument_exposure_currency(instrument)
        region = instrument_region(instrument)
        holdings.append(
            {
                "account_id": holding_account_id,
                "account_name": account.name if account else None,
                "instrument_id": instrument_id,
                "symbol": instrument.symbol,
                "name": instrument.name,
                "asset_type": instrument.asset_type,
                "asset_label": ASSET_LABELS.get(instrument.asset_type, instrument.asset_type),
                "asset_class": asset_class,
                "asset_class_label": ASSET_CLASS_LABELS.get(asset_class, asset_class),
                "market": instrument.market,
                "currency": instrument.currency,
                "exposure_currency": exposure_currency,
                "region": region,
                "region_label": REGION_LABELS.get(region, region),
                "quantity": round(quantity, 6),
                "avg_cost": round(state["avg_cost"], 6),
                "price": round(price, 6),
                "price_date": price_date,
                "price_source": price_source,
                "market_value": round(market_value, 2),
                "cost_basis": round(cost_basis, 2),
                "unrealized_pnl": round(unrealized, 2),
                "unrealized_pnl_pct": round(unrealized / cost_basis * 100, 2) if cost_basis else 0.0,
                "realized_pnl": round(realized, 2),
                "income": round(income, 2),
                "fx_rate": fx,
                "market_value_base": round(market_value * fx, 2),
                "cost_basis_base": round(cost_basis * fx, 2),
                "unrealized_pnl_base": round(unrealized * fx, 2),
                "realized_pnl_base": round(realized * fx, 2),
                "income_base": round(income * fx, 2),
                "weight_pct": 0.0,
            }
        )
        securities_value += market_value * fx
        cost_basis_base += cost_basis * fx
        unrealized_base += unrealized * fx

    cash_positions: list[dict] = []
    cash_value = 0.0
    for (cash_account_id, currency), amount in cash.items():
        if abs(amount) < 0.01:
            continue
        cash_by_currency[currency] += amount
        account = accounts.get(cash_account_id)
        fx = fx_lookup(currency, base_currency, as_of)
        if fx is None:
            warnings.append(f"缺少 {currency}/{base_currency} 匯率，暫以 1 換算")
            fx = 1.0
        cash_positions.append(
            {
                "account_id": cash_account_id,
                "account_name": account.name if account else None,
                "account_type": account.account_type if account else None,
                "currency": currency,
                "amount": round(amount, 2),
                "fx_rate": fx,
                "value_base": round(amount * fx, 2),
                "weight_pct": 0.0,
            }
        )
        cash_value += amount * fx

    total_value = securities_value + cash_value

    for holding in holdings:
        holding["weight_pct"] = (
            round(holding["market_value_base"] / total_value * 100, 2) if total_value else 0.0
        )
    for position in cash_positions:
        position["weight_pct"] = (
            round(position["value_base"] / total_value * 100, 2) if total_value else 0.0
        )

    by_class: dict[str, float] = defaultdict(float)
    by_currency: dict[str, float] = defaultdict(float)
    by_exposure: dict[str, float] = defaultdict(float)
    by_region: dict[str, float] = defaultdict(float)
    by_account: dict[str, float] = defaultdict(float)
    for holding in holdings:
        by_class[holding["asset_class"]] += holding["market_value_base"]
        by_currency[holding["currency"]] += holding["market_value_base"]
        by_exposure[holding["exposure_currency"]] += holding["market_value_base"]
        if holding["asset_class"] == "stock":
            by_region[holding["region"]] += holding["market_value_base"]
        by_account[holding["account_name"] or "-"] += holding["market_value_base"]
    for position in cash_positions:
        by_class["cash"] += position["value_base"]
        by_currency[position["currency"]] += position["value_base"]
        by_exposure[position["currency"]] += position["value_base"]
        by_account[position["account_name"] or "-"] += position["value_base"]

    stock_value = sum(by_region.values())

    def slices(
        data: dict[str, float],
        labels: dict[str, str] | None = None,
        total: float | None = None,
    ) -> list[dict]:
        denominator = total_value if total is None else total
        out = []
        for key, value in sorted(data.items(), key=lambda kv: kv[1], reverse=True):
            if abs(value) < 0.01:
                continue
            out.append(
                {
                    "key": key,
                    "label": (labels or {}).get(key, key),
                    "value": round(value, 2),
                    "pct": round(value / denominator * 100, 2) if denominator else 0.0,
                }
            )
        return out

    holdings.sort(key=lambda h: h["market_value_base"], reverse=True)
    cash_positions.sort(key=lambda p: p["value_base"], reverse=True)

    account = accounts.get(account_id) if account_id is not None else None
    currency_codes = (
        set(securities_by_currency)
        | set(cost_basis_by_currency)
        | set(unrealized_by_currency)
        | set(realized_by_currency)
        | set(income_by_currency)
        | set(cash_by_currency)
    )
    if account:
        currency_codes.add(account.currency)
    totals_by_currency = {
        code: {
            "total_value": round(securities_by_currency.get(code, 0.0) + cash_by_currency.get(code, 0.0), 2),
            "securities_value": round(securities_by_currency.get(code, 0.0), 2),
            "cash_value": round(cash_by_currency.get(code, 0.0), 2),
            "cost_basis": round(cost_basis_by_currency.get(code, 0.0), 2),
            "unrealized_pnl": round(unrealized_by_currency.get(code, 0.0), 2),
            "realized_pnl": round(realized_by_currency.get(code, 0.0), 2),
            "income": round(income_by_currency.get(code, 0.0), 2),
        }
        for code in sorted(currency_codes)
    }

    return {
        "as_of": as_of.isoformat(),
        "base_currency": base_currency,
        "account_id": account_id,
        "account_currency": account.currency if account else None,
        "totals_by_currency": totals_by_currency,
        "total_value": round(total_value, 2),
        "securities_value": round(securities_value, 2),
        "cash_value": round(cash_value, 2),
        "cost_basis": round(cost_basis_base, 2),
        "unrealized_pnl": round(unrealized_base, 2),
        "unrealized_pnl_pct": round(unrealized_base / cost_basis_base * 100, 2)
        if cost_basis_base
        else 0.0,
        "realized_pnl": round(realized_base, 2),
        "income": round(income_base, 2),
        "holdings_count": len(holdings),
        "accounts_count": 1 if account_id is not None else len(accounts),
        "holdings": holdings,
        "holdings_aggregated": _aggregate_holdings(holdings, total_value),
        "cash_positions": cash_positions,
        "allocation_by_class": slices(by_class, ASSET_CLASS_LABELS),
        "allocation_by_currency": slices(by_currency),
        "allocation_by_exposure": slices(by_exposure),
        "allocation_by_region": slices(by_region, REGION_LABELS, total=stock_value),
        "allocation_by_account": slices(by_account),
        "stock_value": round(stock_value, 2),
        "warnings": warnings,
    }


INTERVALS = ("day", "week", "month")


def _sample_dates(start: date, end: date, interval: str) -> list[date]:
    """Dates to plot; week/month use the last available day in each bucket."""
    if interval == "day":
        days: list[date] = []
        day = start
        while day <= end:
            days.append(day)
            day += timedelta(days=1)
        return days

    buckets: dict[object, date] = {}
    day = start
    while day <= end:
        key = day - timedelta(days=day.weekday()) if interval == "week" else (day.year, day.month)
        buckets[key] = day
        day += timedelta(days=1)
    return [buckets[key] for key in sorted(buckets)]


def build_net_worth_history(
    start: date | None,
    end: date,
    base_currency: str,
    interval: str = "day",
) -> dict:
    """Total portfolio value over time, reusing the dashboard's valuation."""
    if interval not in INTERVALS:
        raise ValueError("interval must be day, week or month")
    if start is not None and start > end:
        raise ValueError("start must be on or before end")

    first = db.session.execute(db.select(db.func.min(Transaction.trade_date))).scalar()
    if start is None:
        start = first or end
    elif first is not None:
        start = max(start, first)
    if start > end:
        start = end

    indexes = ValuationIndex(end)
    points: list[dict] = []
    warnings: list[str] = []
    for day in _sample_dates(start, end, interval):
        snapshot = build_portfolio(day, base_currency, indexes=indexes)
        points.append(
            {
                "date": day.isoformat(),
                "total_value": snapshot["total_value"],
                "securities_value": snapshot["securities_value"],
                "cash_value": snapshot["cash_value"],
            }
        )
        warnings.extend(snapshot["warnings"])

    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "base_currency": base_currency,
        "interval": interval,
        "points": points,
        "warnings": list(dict.fromkeys(warnings)),
    }
