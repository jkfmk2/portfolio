from __future__ import annotations

import uuid
from decimal import Decimal

from flask import Blueprint, jsonify, request
from sqlalchemy import or_

from ..extensions import db
from ..models import Account, Instrument, Transaction
from ..schemas import TransactionIn, TransactionUpdate, TransferIn
from ..validation import query_date
from ..services.bonds import normalize_trade, validate_bond_ledger, validate_redemption
from .common import apply_fields, error, get_json, parse, serialized_write

bp = Blueprint("transactions", __name__, url_prefix="/transactions")

TRADE_TYPES = {"buy", "sell", "split", "redeem"}


def _paired_legs(txn: Transaction) -> list[Transaction] | None:
    """All legs of a transfer group, or ``None`` for a standalone transaction."""
    if not txn.transfer_group_id:
        return None
    return Transaction.query.filter(
        Transaction.transfer_group_id == txn.transfer_group_id
    ).all()


def _resolve_transfer(payload):
    """Validate a transfer payload; return (source, target, credited amount)."""
    source = db.session.get(Account, payload.from_account_id)
    target = db.session.get(Account, payload.to_account_id)
    if not source or not target:
        return None, error("account_not_found", 404)
    if source.id == target.id:
        return None, error("same_account", 400)
    if source.currency != target.currency and payload.to_amount is None:
        return None, error("to_amount_required", 400)
    amount_in = payload.to_amount if payload.to_amount is not None else payload.amount
    return (source, target, amount_in), None


def _write_transfer_legs(out_leg, in_leg, source, target, payload, amount_in) -> None:
    """Write the shared transfer values onto both legs."""
    for leg, account, gross in (
        (out_leg, source, payload.amount),
        (in_leg, target, amount_in),
    ):
        leg.account_id = account.id
        leg.type = "transfer_out" if leg is out_leg else "transfer_in"
        leg.trade_date = payload.trade_date
        leg.gross_amount = gross
        leg.currency = account.currency
        leg.note = payload.note
        leg.instrument_id = None
        leg.cash_account_id = None
        leg.quantity = 0
        leg.price = 0
        leg.fee = 0
        leg.tax = 0


def _update_transfer_leg(txn: Transaction, legs: list[Transaction], changes: dict):
    """Edit one transfer leg while keeping its sibling consistent."""
    sibling = next((leg for leg in legs if leg.id != txn.id), None)

    if "type" in changes and changes["type"] != txn.type:
        return error("transfer_type_immutable", 400)
    if changes.get("instrument_id") is not None or changes.get("cash_account_id") is not None:
        return error("transfer_fields_invalid", 400)
    _, err = _validate_update(txn, changes)
    if err:
        return err

    account_id = changes.get("account_id", txn.account_id)
    account = db.session.get(Account, account_id)
    if not account:
        return error("account_not_found", 404)
    if sibling is not None and sibling.account_id == account.id:
        return error("same_account", 400)

    # A transfer leg's currency always follows the account it belongs to.
    changes["currency"] = account.currency

    for key in ("account_id", "currency", "trade_date", "gross_amount", "note"):
        if key in changes:
            setattr(txn, key, changes[key])

    # Transfer legs are plain cash movements: no instrument, fees or units.
    for leg in legs:
        leg.instrument_id = None
        leg.cash_account_id = None
        leg.quantity = 0
        leg.price = 0
        leg.fee = 0
        leg.tax = 0

    if sibling is not None:
        sibling.trade_date = txn.trade_date
        sibling.note = txn.note
        # Same-currency transfers must stay balanced. A cross-currency pair
        # keeps the sibling's credited amount, which is an explicit FX value.
        if sibling.currency == txn.currency:
            sibling.gross_amount = txn.gross_amount

    db.session.commit()
    return jsonify(txn.to_dict())


def _validate_update(txn: Transaction, changes: dict):
    """Validate the final row before mutating either it or a transfer sibling."""
    merged = {name: getattr(txn, name) for name in TransactionIn.model_fields}
    merged.update(changes)
    if "gross_amount" not in changes and merged["type"] in ("buy", "sell", "redeem"):
        merged["gross_amount"] = None
    return parse(TransactionIn, merged)


@bp.get("")
def list_transactions():
    try:
        start = query_date(request.args.get("start"))
        end = query_date(request.args.get("end"))
    except ValueError:
        return error("invalid_date", 400)
    if start is not None and end is not None and start > end:
        return error("invalid_date_range", 400)
    query = Transaction.query

    account_id = request.args.get("account_id", type=int)
    if account_id:
        # "Involves this account": either the holding or the funding side.
        query = query.filter(
            or_(Transaction.account_id == account_id, Transaction.cash_account_id == account_id)
        )
    cash_account_id = request.args.get("cash_account_id", type=int)
    if cash_account_id:
        query = query.filter(Transaction.cash_account_id == cash_account_id)
    instrument_id = request.args.get("instrument_id", type=int)
    if instrument_id:
        query = query.filter(Transaction.instrument_id == instrument_id)
    transfer_group_id = request.args.get("transfer_group_id")
    if transfer_group_id:
        query = query.filter(Transaction.transfer_group_id == transfer_group_id)
    txn_type = request.args.get("type")
    if txn_type:
        query = query.filter(Transaction.type == txn_type)
    if start:
        query = query.filter(Transaction.trade_date >= start)
    if end:
        query = query.filter(Transaction.trade_date <= end)

    total = query.count()
    limit = max(1, min(request.args.get("limit", default=200, type=int) or 200, 1000))
    offset = max(request.args.get("offset", default=0, type=int) or 0, 0)

    items = (
        query.order_by(Transaction.trade_date.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return jsonify({"items": [t.to_dict() for t in items], "total": total})


@bp.post("")
@serialized_write
def create_transaction():
    try:
        data = normalize_trade(get_json())
    except ValueError as exc:
        return error(str(exc), 400)
    payload, err = parse(TransactionIn, data)
    if err:
        return err

    if payload.type == "redeem" and payload.external_id:
        previous = Transaction.query.filter_by(type="redeem", external_id=payload.external_id).first()
        if previous:
            fields = ("account_id", "cash_account_id", "instrument_id", "trade_date", "note")
            numeric = ("quantity", "price", "fee", "tax")
            different = any(getattr(previous, key) != getattr(payload, key) for key in fields)
            different |= any(
                Decimal(str(getattr(previous, key))) != Decimal(str(getattr(payload, key))).quantize(
                    Decimal(".000001") if key in ("quantity", "price") else Decimal(".0001")
                ) for key in numeric
            )
            different |= bool(payload.currency and payload.currency != previous.currency)
            if different:
                return error("兌付請求識別碼已用於不同交易", 409)
            return jsonify(previous.to_dict()), 200

    account = db.session.get(Account, payload.account_id)
    if not account:
        return error("account_not_found", 404)

    instrument = None
    if payload.instrument_id is not None:
        instrument = db.session.get(Instrument, payload.instrument_id)
        if not instrument:
            return error("instrument_not_found", 404)

    if payload.type in TRADE_TYPES and instrument is None:
        return error("instrument_required_for_trade", 400)

    cash_account_id = payload.cash_account_id
    if instrument is None:
        cash_account_id = None
    elif cash_account_id is not None and not db.session.get(Account, cash_account_id):
        return error("cash_account_not_found", 404)

    currency = payload.currency or (instrument.currency if instrument else account.currency)
    gross = payload.gross_amount
    if gross is None:
        gross = payload.quantity * payload.price

    txn = Transaction(
        account_id=payload.account_id,
        cash_account_id=cash_account_id,
        instrument_id=payload.instrument_id,
        type=payload.type,
        trade_date=payload.trade_date,
        quantity=payload.quantity,
        price=payload.price,
        gross_amount=gross,
        fee=payload.fee,
        tax=payload.tax,
        currency=currency,
        fx_rate=payload.fx_rate if payload.fx_rate is not None else 1,
        note=payload.note,
        external_id=payload.external_id,
    )
    db.session.add(txn)
    try:
        validate_redemption(txn)
        validate_bond_ledger({(txn.account_id, txn.instrument_id)})
    except ValueError as exc:
        db.session.rollback()
        return error(str(exc), 409)
    db.session.commit()
    return jsonify(txn.to_dict()), 201


@bp.post("/transfer")
def create_transfer():
    """Create both legs of an internal account-to-account transfer atomically."""
    payload, err = parse(TransferIn, get_json())
    if err:
        return err

    resolved, err = _resolve_transfer(payload)
    if err:
        return err
    source, target, amount_in = resolved

    group_id = str(uuid.uuid4())
    out_leg = Transaction(transfer_group_id=group_id)
    in_leg = Transaction(transfer_group_id=group_id)
    _write_transfer_legs(out_leg, in_leg, source, target, payload, amount_in)
    db.session.add_all([out_leg, in_leg])
    db.session.commit()
    return jsonify({"transactions": [out_leg.to_dict(), in_leg.to_dict()]}), 201


@bp.patch("/transfer/<group_id>")
def update_transfer(group_id: str):
    """Edit both legs of a transfer group as one atomic operation."""
    legs = (
        Transaction.query.filter(Transaction.transfer_group_id == group_id)
        .order_by(Transaction.type.asc())
        .all()
    )
    if len(legs) != 2 or {leg.type for leg in legs} != {"transfer_in", "transfer_out"}:
        return error("transfer_group_not_found", 404)

    payload, err = parse(TransferIn, get_json())
    if err:
        return err
    resolved, err = _resolve_transfer(payload)
    if err:
        return err
    source, target, amount_in = resolved

    out_leg = next(leg for leg in legs if leg.type == "transfer_out")
    in_leg = next(leg for leg in legs if leg.type == "transfer_in")
    _write_transfer_legs(out_leg, in_leg, source, target, payload, amount_in)
    db.session.commit()
    return jsonify({"transactions": [out_leg.to_dict(), in_leg.to_dict()]})


@bp.get("/<int:txn_id>")
def get_transaction(txn_id: int):
    txn = db.session.get(Transaction, txn_id)
    if not txn:
        return error("transaction_not_found", 404)
    return jsonify(txn.to_dict())


@bp.patch("/<int:txn_id>")
@serialized_write
def update_transaction(txn_id: int):
    txn = db.session.get(Transaction, txn_id)
    if not txn:
        return error("transaction_not_found", 404)

    old_pair = (txn.account_id, txn.instrument_id)
    try:
        data = normalize_trade(get_json(), txn)
    except ValueError as exc:
        return error(str(exc), 400)
    payload, err = parse(TransactionUpdate, data)
    if err:
        return err
    changes = payload.model_dump(exclude_unset=True)
    if txn.type == "redeem" and "external_id" in changes and changes["external_id"] != txn.external_id:
        return error("兌付請求識別碼不可更改", 409)

    paired = _paired_legs(txn)
    if paired is not None:
        return _update_transfer_leg(txn, paired, changes)

    if "account_id" in changes and not db.session.get(Account, changes["account_id"]):
        return error("account_not_found", 404)
    if changes.get("instrument_id") is not None:
        if not db.session.get(Instrument, changes["instrument_id"]):
            return error("instrument_not_found", 404)
    if changes.get("cash_account_id") is not None:
        if not db.session.get(Account, changes["cash_account_id"]):
            return error("cash_account_not_found", 404)

    final_type = changes.get("type", txn.type)
    final_instrument_id = changes.get("instrument_id", txn.instrument_id)
    if final_type in TRADE_TYPES and final_instrument_id is None:
        return error("instrument_required_for_trade", 400)

    _, err = _validate_update(txn, changes)
    if err:
        return err

    apply_fields(txn, changes)
    # Cash accounts only make sense for transactions that reference an instrument.
    if txn.instrument_id is None:
        txn.cash_account_id = None
    if "gross_amount" not in changes and txn.type in ("buy", "sell", "redeem"):
        txn.gross_amount = float(txn.quantity) * float(txn.price)
    try:
        validate_redemption(txn)
        validate_bond_ledger({old_pair, (txn.account_id, txn.instrument_id)})
    except ValueError as exc:
        db.session.rollback()
        return error(str(exc), 409)
    db.session.commit()
    return jsonify(txn.to_dict())


@bp.delete("/<int:txn_id>")
@serialized_write
def delete_transaction(txn_id: int):
    txn = db.session.get(Transaction, txn_id)
    if not txn:
        return error("transaction_not_found", 404)
    pair = (txn.account_id, txn.instrument_id)
    for leg in _paired_legs(txn) or [txn]:
        db.session.delete(leg)
    try:
        validate_bond_ledger({pair})
    except ValueError as exc:
        db.session.rollback()
        return error(str(exc), 409)
    db.session.commit()
    return "", 204
