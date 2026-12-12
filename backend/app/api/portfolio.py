from __future__ import annotations

from datetime import date

from flask import Blueprint, current_app, jsonify, request

from ..extensions import db
from ..models import Transaction
from ..services.portfolio import INTERVALS, build_net_worth_history, build_portfolio
from ..validation import query_date
from .common import error, range_too_large

bp = Blueprint("portfolio", __name__, url_prefix="/portfolio")


def _as_of() -> date:
    return query_date(request.args.get("date"), date.today())


@bp.get("/summary")
def summary():
    base = (request.args.get("base") or current_app.config["BASE_CURRENCY"]).upper()
    account_id = request.args.get("account_id", type=int)
    try:
        as_of = _as_of()
    except ValueError:
        return error("invalid_date", 400)
    return jsonify(build_portfolio(as_of, base, account_id))


@bp.get("/history")
def history():
    base = (request.args.get("base") or current_app.config["BASE_CURRENCY"]).upper()
    interval = (request.args.get("interval") or "day").lower()
    if interval not in INTERVALS:
        return error("invalid_interval", 400)

    try:
        start = query_date(request.args.get("from"))
        end = query_date(request.args.get("to"), date.today())
    except ValueError:
        return error("invalid_date", 400)
    if start is not None and start > end:
        return error("invalid_date_range", 400)
    if start is not None and range_too_large(start, end):
        return error("date_range_too_large", 400)

    first = db.session.execute(db.select(db.func.min(Transaction.trade_date))).scalar()
    effective_start = max(start, first) if start and first else (start or first or end)
    if effective_start <= end and range_too_large(effective_start, end):
        return error("date_range_too_large", 400)
    if interval == "day" and (end - effective_start).days > 10 * 366:
        return error("date_range_too_large", 400)
    if end.year == 9999:
        return error("date_range_too_large", 400)

    try:
        return jsonify(build_net_worth_history(start, end, base, interval))
    except ValueError:
        return error("invalid_date_range", 400)


@bp.get("/holdings")
def holdings():
    base = (request.args.get("base") or current_app.config["BASE_CURRENCY"]).upper()
    account_id = request.args.get("account_id", type=int)
    try:
        as_of = _as_of()
    except ValueError:
        return error("invalid_date", 400)
    data = build_portfolio(as_of, base, account_id)
    return jsonify(
        {
            "as_of": data["as_of"],
            "base_currency": data["base_currency"],
            "account_id": data["account_id"],
            "holdings": data["holdings"],
            "cash_positions": data["cash_positions"],
            "warnings": data["warnings"],
        }
    )
