from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from urllib.parse import quote
from urllib.request import Request, urlopen

from flask import current_app, has_app_context

from ..extensions import db
from ..models import Account, FxRate, Instrument, Price

TWSE_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
YAHOO_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
)
FRANKFURTER_RATES_URL = (
    "https://api.frankfurter.dev/v2/rates?base={base}&quotes={quotes}"
)

FETCH_TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (compatible; portfolio-tracker/1.0)"
PRICE_ASSET_TYPES = ("stock", "etf")
LSE_EXCHANGES = {"LSE", "LSE1", "LONDON", "XLON", "L"}

Fetcher = Callable[[str], Any]
PriceQuote = tuple[date, Decimal]
FxQuote = dict[str, Any]


def fetch_json(url: str) -> Any:
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urlopen(request, timeout=FETCH_TIMEOUT) as response:
        return json.load(response)


def _fetcher(fetch: Fetcher | None) -> Fetcher:
    return fetch or fetch_json


def _to_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number <= 0:
        return None
    return number


def _roc_date(value: Any) -> date | None:
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) != 7:
        return None
    try:
        return date(int(digits[:3]) + 1911, int(digits[3:5]), int(digits[5:7]))
    except ValueError:
        return None


def _iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _is_tw(instrument: Instrument) -> bool:
    market = (instrument.market or "").upper()
    exchange = (instrument.exchange or "").upper()
    return market in {"TW", "TAIWAN", "TWD"} or exchange in {
        "TWSE",
        "TPEX",
        "TWO",
        "OTC",
    }


def _prefers_tpex(instrument: Instrument) -> bool:
    exchange = (instrument.exchange or "").upper()
    return exchange in {"TPEX", "TWO", "OTC"} or "TPEX" in exchange


def _yahoo_symbol(instrument: Instrument) -> str:
    symbol = instrument.symbol.strip().upper()
    exchange = (instrument.exchange or "").upper()
    market = (instrument.market or "").upper()
    is_lse = exchange in LSE_EXCHANGES or market in {"LSE", "LONDON", "UK"}
    if is_lse and not symbol.endswith(".L"):
        return f"{symbol}.L"
    return symbol


def fetch_twse_prices(fetch: Fetcher | None = None) -> dict[str, PriceQuote]:
    rows = _fetcher(fetch)(TWSE_URL) or []
    prices: dict[str, PriceQuote] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("Code") or "").strip().upper()
        day = _roc_date(row.get("Date"))
        close = _to_decimal(row.get("ClosingPrice"))
        if symbol and day and close:
            prices[symbol] = (day, close)
    return prices


def fetch_tpex_prices(fetch: Fetcher | None = None) -> dict[str, PriceQuote]:
    rows = _fetcher(fetch)(TPEX_URL) or []
    prices: dict[str, PriceQuote] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        symbol = str(row.get("SecuritiesCompanyCode") or "").strip().upper()
        day = _roc_date(row.get("Date"))
        close = _to_decimal(row.get("Close"))
        if symbol and day and close:
            prices[symbol] = (day, close)
    return prices


def fetch_yahoo_price(symbol: str, fetch: Fetcher | None = None) -> PriceQuote | None:
    url = YAHOO_CHART_URL.format(symbol=quote(symbol, safe=""))
    payload = _fetcher(fetch)(url) or {}
    chart = payload.get("chart") if isinstance(payload, dict) else None
    results = chart.get("result") if isinstance(chart, dict) else None
    if not results or not isinstance(results[0], dict):
        return None

    result = results[0]
    timestamps = result.get("timestamp") or []
    indicators = result.get("indicators") or {}
    quotes = indicators.get("quote") or []
    closes = (quotes[0].get("close") or []) if quotes and isinstance(quotes[0], dict) else []

    for timestamp, raw_close in reversed(list(zip(timestamps, closes))):
        close = _to_decimal(raw_close)
        if not close or timestamp is None:
            continue
        try:
            day = datetime.fromtimestamp(float(timestamp), tz=timezone.utc).date()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        return day, close
    return None


def fetch_fx_rates(
    base: str, quotes: list[str], fetch: Fetcher | None = None
) -> list[FxQuote]:
    if not quotes:
        return []
    base_code = base.upper()
    quote_codes = [code.upper() for code in quotes]
    url = FRANKFURTER_RATES_URL.format(
        base=quote(base_code.lower(), safe=""),
        quotes=quote(",".join(quote_codes), safe=","),
    )
    payload = _fetcher(fetch)(url) or {}

    if isinstance(payload, list):
        raw_rows = payload
    elif isinstance(payload, dict) and isinstance(payload.get("rates"), dict):
        fallback_date = _iso_date(payload.get("date")) or date.today()
        raw_rows = [
            {
                "date": fallback_date.isoformat(),
                "base": payload.get("base", base_code),
                "quote": code,
                "rate": value,
            }
            for code, value in payload["rates"].items()
        ]
    elif isinstance(payload, dict):
        raw_rows = [payload]
    else:
        return []

    results: list[FxQuote] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        day = _iso_date(row.get("date"))
        rate = _to_decimal(row.get("rate"))
        row_base = str(row.get("base") or base_code).upper()
        row_quote = str(row.get("quote") or "").upper()
        if day and rate and row_base == base_code and row_quote in quote_codes:
            results.append({"date": day, "base": row_base, "quote": row_quote, "rate": rate})
    return results


def _upsert_price(
    instrument: Instrument,
    day: date,
    close: Decimal,
    source: str,
    stats: dict[str, Any],
) -> None:
    row = Price.query.filter_by(instrument_id=instrument.id, date=day).first()
    if row is None:
        db.session.add(
            Price(
                instrument_id=instrument.id,
                date=day,
                close=close,
                currency=instrument.currency,
                source=source,
            )
        )
        stats["added"] += 1
    else:
        row.close = close
        row.currency = instrument.currency
        row.source = source
        stats["updated"] += 1


def _upsert_fx_rate(
    base: str, quote: str, day: date, rate: Decimal, stats: dict[str, Any]
) -> None:
    row = FxRate.query.filter_by(
        base_currency=base, quote_currency=quote, date=day
    ).first()
    if row is None:
        db.session.add(
            FxRate(
                base_currency=base,
                quote_currency=quote,
                date=day,
                rate=rate,
                source="frankfurter",
            )
        )
        stats["added"] += 1
    else:
        row.rate = rate
        row.source = "frankfurter"
        stats["updated"] += 1


def _needed_fx_pairs(base_currency: str, instruments: list[Instrument]) -> list[tuple[str, str]]:
    base = base_currency.upper()
    currencies = {base}
    currencies.update(
        account.currency.upper() for account in Account.query.all() if account.currency
    )
    currencies.update(
        instrument.currency.upper() for instrument in instruments if instrument.currency
    )
    currencies.discard("USD")
    return [("USD", code) for code in sorted(currencies)]


def update_market_data(fetch: Fetcher | None = None) -> dict[str, Any]:
    """Fetch the latest quotes and upsert them into prices and fx_rates."""
    fetcher = _fetcher(fetch)
    result: dict[str, Any] = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "prices": {"added": 0, "updated": 0, "skipped": 0, "total": 0, "skipped_items": []},
        "fx_rates": {"added": 0, "updated": 0, "skipped": 0, "total": 0, "skipped_items": []},
        "errors": [],
    }

    instruments = (
        Instrument.query.filter(
            Instrument.is_active.is_(True),
            Instrument.asset_type.in_(PRICE_ASSET_TYPES),
        )
        .order_by(Instrument.id.asc())
        .all()
    )
    price_stats = result["prices"]
    price_stats["total"] = len(instruments)

    twse_prices: dict[str, PriceQuote] = {}
    tpex_prices: dict[str, PriceQuote] = {}
    if any(_is_tw(instrument) for instrument in instruments):
        try:
            twse_prices = fetch_twse_prices(fetcher)
        except Exception as exc:  # noqa: BLE001 - provider errors must not stop other sources
            result["errors"].append(f"TWSE: {exc}")
        try:
            tpex_prices = fetch_tpex_prices(fetcher)
        except Exception as exc:  # noqa: BLE001
            result["errors"].append(f"TPEx: {exc}")

    for instrument in instruments:
        symbol = instrument.symbol.strip().upper()
        selected: tuple[str, date, Decimal] | None = None

        if _is_tw(instrument):
            sources = (
                [("tpex", tpex_prices), ("twse", twse_prices)]
                if _prefers_tpex(instrument)
                else [("twse", twse_prices), ("tpex", tpex_prices)]
            )
            for source_name, table in sources:
                if symbol in table:
                    day, close = table[symbol]
                    selected = (source_name, day, close)
                    break
            if selected is None:
                suffix = ".TWO" if _prefers_tpex(instrument) else ".TW"
                try:
                    yahoo_quote = fetch_yahoo_price(f"{symbol}{suffix}", fetcher)
                except Exception as exc:  # noqa: BLE001
                    result["errors"].append(f"{symbol}: {exc}")
                    yahoo_quote = None
                if yahoo_quote:
                    selected = ("yahoo", *yahoo_quote)
        else:
            try:
                yahoo_quote = fetch_yahoo_price(_yahoo_symbol(instrument), fetcher)
            except Exception as exc:  # noqa: BLE001
                result["errors"].append(f"{symbol}: {exc}")
                yahoo_quote = None
            if yahoo_quote:
                selected = ("yahoo", *yahoo_quote)

        if selected is None:
            price_stats["skipped"] += 1
            price_stats["skipped_items"].append(f"{symbol}: no quote")
            continue

        source_name, day, close = selected
        _upsert_price(instrument, day, close, source_name, price_stats)

    if price_stats["added"] or price_stats["updated"]:
        try:
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            result["errors"].append(f"寫入價格失敗: {exc}")
            price_stats["added"] = 0
            price_stats["updated"] = 0

    base_currency = (
        current_app.config.get("BASE_CURRENCY", "TWD") if has_app_context() else "TWD"
    )
    pairs = _needed_fx_pairs(str(base_currency), instruments)
    fx_stats = result["fx_rates"]
    fx_stats["total"] = len(pairs)
    if pairs:
        try:
            rates = fetch_fx_rates("USD", [code for _, code in pairs], fetcher)
        except Exception as exc:  # noqa: BLE001
            result["errors"].append(f"Frankfurter: {exc}")
            rates = []

        rates_by_quote = {row["quote"]: row for row in rates}
        for _, quote_code in pairs:
            row = rates_by_quote.get(quote_code)
            if not row:
                fx_stats["skipped"] += 1
                fx_stats["skipped_items"].append(f"USD/{quote_code}: no rate")
                continue
            _upsert_fx_rate(
                "USD", quote_code, row["date"], row["rate"], fx_stats
            )

        if fx_stats["added"] or fx_stats["updated"]:
            try:
                db.session.commit()
            except Exception as exc:  # noqa: BLE001
                db.session.rollback()
                result["errors"].append(f"寫入匯率失敗: {exc}")
                fx_stats["added"] = 0
                fx_stats["updated"] = 0

    return result
