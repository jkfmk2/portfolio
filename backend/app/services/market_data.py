from __future__ import annotations

import json
import re
import time
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Callable
from urllib.error import HTTPError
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
YAHOO_HISTORY_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    "?period1={start}&period2={end}&interval=1d&events=div%2Csplit"
)
FRANKFURTER_RATES_URL = (
    "https://api.frankfurter.dev/v2/rates?base={base}&quotes={quotes}"
)
FRANKFURTER_HISTORY_URL = (
    "https://api.frankfurter.dev/v2/rates"
    "?from={start}&to={end}&base={base}&quotes={quotes}"
)

FETCH_TIMEOUT = 15
FETCH_RETRIES = 5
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
    for attempt in range(FETCH_RETRIES):
        try:
            with urlopen(request, timeout=FETCH_TIMEOUT) as response:
                return json.load(response)
        except HTTPError as exc:
            # Backfill issues many requests back-to-back; providers may answer
            # 429/5xx transiently. Retry with backoff before giving up.
            if exc.code not in {429, 500, 502, 503, 504} or attempt == FETCH_RETRIES - 1:
                raise
            time.sleep(2**attempt)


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


def _timestamp_date(value: Any) -> date | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _period_timestamp(value: date) -> int:
    return int(datetime(value.year, value.month, value.day, tzinfo=timezone.utc).timestamp())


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
        day = _timestamp_date(timestamp)
        if not close or day is None:
            continue
        return day, close
    return None


def _yahoo_split_factors(result: dict[str, Any]) -> list[tuple[date, Decimal]]:
    """Return (effective date, ratio) for each split reported by Yahoo."""
    events = result.get("events") or {}
    splits = events.get("splits") if isinstance(events, dict) else None
    factors: list[tuple[date, Decimal]] = []
    if isinstance(splits, dict):
        for raw_timestamp, info in splits.items():
            day = _timestamp_date(raw_timestamp)
            numerator = _to_decimal((info or {}).get("numerator"))
            denominator = _to_decimal((info or {}).get("denominator"))
            if day is not None and numerator and denominator:
                factors.append((day, numerator / denominator))
    return sorted(factors, key=lambda row: row[0])


def fetch_yahoo_history(
    symbol: str, start: date, end: date, fetch: Fetcher | None = None
) -> list[PriceQuote]:
    """Fetch daily closes and undo Yahoo's split adjustment for each day."""
    url = YAHOO_HISTORY_CHART_URL.format(
        symbol=quote(symbol, safe=""),
        start=_period_timestamp(start),
        end=_period_timestamp(end),
    )
    payload = _fetcher(fetch)(url) or {}
    chart = payload.get("chart") if isinstance(payload, dict) else None
    results = chart.get("result") if isinstance(chart, dict) else None
    if not results or not isinstance(results[0], dict):
        return []

    result = results[0]
    timestamps = result.get("timestamp") or []
    indicators = result.get("indicators") or {}
    quotes = indicators.get("quote") or []
    closes = (quotes[0].get("close") or []) if quotes and isinstance(quotes[0], dict) else []
    factors = _yahoo_split_factors(result)

    history: list[PriceQuote] = []
    for timestamp, raw_close in zip(timestamps, closes):
        day = _timestamp_date(timestamp)
        close = _to_decimal(raw_close)
        if day is None or close is None or not (start <= day <= end):
            continue
        # Yahoo's ``close`` is split-adjusted. The ledger records raw share
        # counts and raw split transactions, so historical valuation needs the
        # unadjusted price: multiply by every split that happens after the day.
        multiplier = Decimal(1)
        for split_day, factor in factors:
            if split_day > day:
                multiplier *= factor
        history.append((day, close * multiplier))
    return history


def _parse_fx_quotes(payload: Any, base_code: str, quote_codes: list[str]) -> list[FxQuote]:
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
    return _parse_fx_quotes(payload, base_code, quote_codes)


def fetch_fx_history(
    base: str,
    quotes: list[str],
    start: date,
    end: date,
    fetch: Fetcher | None = None,
) -> list[FxQuote]:
    if not quotes:
        return []
    base_code = base.upper()
    quote_codes = [code.upper() for code in quotes]
    url = FRANKFURTER_HISTORY_URL.format(
        start=start.isoformat(),
        end=end.isoformat(),
        base=quote(base_code.lower(), safe=""),
        quotes=quote(",".join(quote_codes), safe=","),
    )
    payload = _fetcher(fetch)(url) or {}
    rows = _parse_fx_quotes(payload, base_code, quote_codes)
    return [row for row in rows if start <= row["date"] <= end]


def _upsert_price(
    instrument: Instrument,
    day: date,
    close: Decimal,
    source: str,
    stats: dict[str, Any],
    overwrite: bool = True,
    existing: dict[date, Price] | None = None,
) -> None:
    row = (
        existing.get(day)
        if existing is not None
        else Price.query.filter_by(instrument_id=instrument.id, date=day).first()
    )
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
    elif not overwrite:
        stats["existing"] = stats.get("existing", 0) + 1
    else:
        row.close = close
        row.currency = instrument.currency
        row.source = source
        stats["updated"] += 1


def _upsert_fx_rate(
    base: str,
    quote: str,
    day: date,
    rate: Decimal,
    stats: dict[str, Any],
    overwrite: bool = True,
    existing: dict[date, FxRate] | None = None,
) -> None:
    row = (
        existing.get(day)
        if existing is not None
        else FxRate.query.filter_by(
            base_currency=base, quote_currency=quote, date=day
        ).first()
    )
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
    elif not overwrite:
        stats["existing"] = stats.get("existing", 0) + 1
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


def historical_yahoo_symbol(instrument: Instrument) -> str:
    """Yahoo ticker used for full-history price backfill."""
    symbol = instrument.symbol.strip().upper()
    if _is_tw(instrument):
        if symbol.endswith((".TW", ".TWO")):
            return symbol
        suffix = ".TWO" if _prefers_tpex(instrument) else ".TW"
        return f"{symbol}{suffix}"
    return _yahoo_symbol(instrument)


def backfill_market_data(
    start: date,
    end: date,
    fetch: Fetcher | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Fill historical prices and FX rates; by default keep existing rows."""
    if start > end:
        raise ValueError("start must be on or before end")

    fetcher = _fetcher(fetch)
    result: dict[str, Any] = {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "overwrite": overwrite,
        "prices": {
            "total": 0,
            "added": 0,
            "updated": 0,
            "existing": 0,
            "skipped": 0,
            "skipped_items": [],
        },
        "fx_rates": {
            "total": 0,
            "added": 0,
            "updated": 0,
            "existing": 0,
            "skipped": 0,
            "skipped_items": [],
        },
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

    for instrument in instruments:
        symbol = instrument.symbol.strip().upper()
        try:
            quotes = fetch_yahoo_history(
                historical_yahoo_symbol(instrument), start, end, fetcher
            )
        except Exception as exc:  # noqa: BLE001 - one bad symbol must not stop the rest
            result["errors"].append(f"{symbol}: {exc}")
            price_stats["skipped"] += 1
            price_stats["skipped_items"].append(f"{symbol}: fetch failed")
            continue

        if not quotes:
            price_stats["skipped"] += 1
            price_stats["skipped_items"].append(f"{symbol}: no history")
            continue

        existing_rows = {
            row.date: row
            for row in Price.query.filter(
                Price.instrument_id == instrument.id,
                Price.date >= start,
                Price.date <= end,
            ).all()
        }
        seen: set[date] = set()
        for day, close in quotes:
            if day in seen:
                continue
            seen.add(day)
            _upsert_price(
                instrument, day, close, "yahoo", price_stats, overwrite, existing_rows
            )

    base_currency = (
        current_app.config.get("BASE_CURRENCY", "TWD") if has_app_context() else "TWD"
    )
    pairs = _needed_fx_pairs(str(base_currency), instruments)
    fx_stats = result["fx_rates"]
    fx_stats["total"] = len(pairs)

    for _, quote_code in pairs:
        existing_rows = {
            row.date: row
            for row in FxRate.query.filter(
                FxRate.base_currency == "USD",
                FxRate.quote_currency == quote_code,
                FxRate.date >= start,
                FxRate.date <= end,
            ).all()
        }
        seen_fx: set[date] = set()
        for year in range(start.year, end.year + 1):
            chunk_start = max(start, date(year, 1, 1))
            chunk_end = min(end, date(year, 12, 31))
            try:
                rates = fetch_fx_history(
                    "USD", [quote_code], chunk_start, chunk_end, fetcher
                )
            except Exception as exc:  # noqa: BLE001 - keep the other years
                result["errors"].append(f"USD/{quote_code} {year}: {exc}")
                fx_stats["skipped"] += 1
                fx_stats["skipped_items"].append(f"USD/{quote_code} {year}: fetch failed")
                continue

            if not rates:
                fx_stats["skipped"] += 1
                fx_stats["skipped_items"].append(f"USD/{quote_code} {year}: no rate")
                continue

            for row in rates:
                day = row["date"]
                if day in seen_fx:
                    continue
                seen_fx.add(day)
                _upsert_fx_rate(
                    "USD",
                    quote_code,
                    day,
                    row["rate"],
                    fx_stats,
                    overwrite,
                    existing_rows,
                )

    if any(stats["added"] or stats["updated"] for stats in (price_stats, fx_stats)):
        try:
            db.session.commit()
        except Exception as exc:  # noqa: BLE001
            db.session.rollback()
            result["errors"].append(f"寫入失敗: {exc}")
            for stats in (price_stats, fx_stats):
                stats["added"] = 0
                stats["updated"] = 0

    return result
