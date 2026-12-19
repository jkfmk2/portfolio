"""Bond input conversion and ledger integrity, without a second cost-basis engine."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from ..extensions import db
from ..models import Instrument, Transaction
from .positions import apply_txn, new_state


def decimal_value(value):
    try:
        result = Decimal(str(value))
        if not result.is_finite() or result <= 0 or result >= Decimal("1e14"):
            raise ValueError()
        return result
    except (InvalidOperation, ValueError):
        raise ValueError("債券面額與報價須為有效正數") from None


def quote_to_price(instrument, quote):
    if not instrument or instrument.asset_type != "bond" or instrument.quote_convention != "percent":
        raise ValueError("請先設定債券的百分比報價方式")
    face = decimal_value(instrument.face_value)
    with localcontext() as context:
        context.prec = 60
        price = (decimal_value(quote) * face / 100).quantize(Decimal(".000001"), rounding=ROUND_HALF_UP)
    if not Decimal(".000001") <= price < Decimal("1e14"):
        raise ValueError("換算後的債券單價超出可儲存範圍")
    return price


def normalize_trade(data, existing=None):
    if not isinstance(data, dict):
        raise ValueError("交易資料須為 JSON 物件")
    data = dict(data)
    if "nominal_amount" not in data and "bond_quote" not in data:
        return data
    if not {"nominal_amount", "bond_quote"} <= data.keys():
        raise ValueError("請同時提供總面額與成交報價")
    kind = data.get("type", existing.type if existing else None)
    if kind not in ("buy", "sell", "redeem"):
        raise ValueError("此交易類型不接受債券報價")
    try:
        instrument_id = int(data.get("instrument_id", existing.instrument_id if existing else None))
        if not 0 < instrument_id < 2**63:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        raise ValueError("請選擇有效的債券標的") from None
    instrument = db.session.get(Instrument, instrument_id)
    price = quote_to_price(instrument, data.pop("bond_quote"))
    with localcontext() as context:
        context.prec = 60
        quantity = decimal_value(data.pop("nominal_amount")) / decimal_value(instrument.face_value)
        rounded = quantity.quantize(Decimal(".000001"), rounding=ROUND_HALF_UP)
        gross = (rounded * price).quantize(Decimal(".0001"), rounding=ROUND_HALF_UP)
    if quantity != rounded:
        raise ValueError("總面額換算後的數量最多支援六位小數")
    data.update(quantity=float(rounded), price=float(price))
    data["gross_amount"] = float(gross)
    return data


def validate_bond_ledger(pairs):
    """Replay complete affected timelines, including trades after an edit/delete."""
    db.session.flush()
    for account_id, instrument_id in pairs:
        instrument = db.session.get(Instrument, instrument_id) if instrument_id else None
        if not instrument or instrument.asset_type != "bond":
            continue
        state = new_state(instrument.currency)
        rows = Transaction.query.filter_by(account_id=account_id, instrument_id=instrument_id).order_by(
            Transaction.trade_date, Transaction.id
        ).all()
        for row in rows:
            if row.type == "redeem":
                if instrument.bond_kind != "zero_coupon" or not instrument.maturity_date:
                    raise ValueError("到期兌付目前支援已設定到期日的零息債券")
                if row.trade_date < instrument.maturity_date:
                    raise ValueError("兌付入帳日不可早於到期日；提前處分請用賣出")
                if Decimal(str(row.price)) != Decimal(str(instrument.face_value)):
                    raise ValueError("零息債到期兌付須按面額（報價 100）")
                if row.currency != instrument.currency:
                    raise ValueError("兌付幣別須與債券一致")
                expected = (Decimal(str(row.quantity)) * Decimal(str(row.price))).quantize(
                    Decimal(".0001"), rounding=ROUND_HALF_UP
                )
                if abs(Decimal(str(row.gross_amount)) - expected) > Decimal(".00001"):
                    raise ValueError("兌付成交金額須等於面額")
            sale = apply_txn(state, row)
            if sale and sale["oversold"]:
                raise ValueError("賣出或兌付超過當日可用持倉，請檢查後續交易")


def validate_redemption(txn):
    if txn.type == "redeem":
        db.session.flush()
        instrument = db.session.get(Instrument, txn.instrument_id)
        if not instrument or instrument.asset_type != "bond":
            raise ValueError("到期兌付僅適用於債券")
        if txn.external_id and Transaction.query.filter(
            Transaction.type == "redeem",
            Transaction.external_id == txn.external_id,
            Transaction.id != (txn.id or 0),
        ).first():
            raise ValueError("兌付請求識別碼已用於其他交易")
