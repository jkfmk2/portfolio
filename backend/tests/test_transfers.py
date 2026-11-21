from __future__ import annotations

from datetime import date

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Account, Transaction
from app.services.irr import build_irr_report
from app.services.portfolio import build_portfolio


@pytest.fixture()
def app(tmp_path):
    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
        BASE_CURRENCY = "TWD"

    application = create_app(TestConfig)
    with application.app_context():
        db.drop_all()
        db.create_all()
        yield application


def _accounts(app, bank_currency="TWD", broker_currency="TWD"):
    with app.app_context():
        bank = Account(name="Bank", currency=bank_currency)
        broker = Account(name="Broker", currency=broker_currency)
        db.session.add_all([bank, broker])
        db.session.commit()
        return bank.id, broker.id


def _transfer(client, overrides=None):
    body = dict(
        from_account_id=1,
        to_account_id=2,
        trade_date="2024-02-01",
        amount=20_000,
    )
    body.update(overrides or {})
    return client.post("/api/transactions/transfer", json=body)


def test_transfer_creates_both_legs_atomically(app):
    bank_id, broker_id = _accounts(app)
    client = app.test_client()
    assert client.post(
        "/api/transactions",
        json={
            "account_id": bank_id,
            "type": "deposit",
            "trade_date": "2024-01-01",
            "gross_amount": 100_000,
        },
    ).status_code == 201

    response = _transfer(
        client,
        {
            "from_account_id": bank_id,
            "to_account_id": broker_id,
            "trade_date": "2024-02-01",
            "amount": 20_000,
            "note": "轉到證券戶",
        },
    )

    assert response.status_code == 201
    body = response.get_json()
    assert len(body["transactions"]) == 2

    out_leg, in_leg = body["transactions"]
    assert out_leg["type"] == "transfer_out"
    assert out_leg["account_id"] == bank_id
    assert out_leg["gross_amount"] == pytest.approx(20_000)
    assert out_leg["cash_flow"] == pytest.approx(-20_000)
    assert in_leg["type"] == "transfer_in"
    assert in_leg["account_id"] == broker_id
    assert in_leg["gross_amount"] == pytest.approx(20_000)
    assert in_leg["cash_flow"] == pytest.approx(20_000)

    for leg in (out_leg, in_leg):
        assert leg["trade_date"] == "2024-02-01"
        assert leg["currency"] == "TWD"
        assert leg["fee"] == 0
        assert leg["tax"] == 0
        assert leg["note"] == "轉到證券戶"

    with app.app_context():
        assert Transaction.query.count() == 3
        portfolio = build_portfolio(date(2024, 2, 1), "TWD")
        cash = {row["account_id"]: row["amount"] for row in portfolio["cash_positions"]}
        assert cash[bank_id] == pytest.approx(80_000)
        assert cash[broker_id] == pytest.approx(20_000)
        assert portfolio["total_value"] == pytest.approx(100_000)

        # Transfers are internal and must not show up as IRR contributions.
        report = build_irr_report(date(2024, 1, 1), date(2024, 12, 31), "TWD")
        assert [flow["type"] for flow in report["flows"]] == ["deposit"]
        assert report["summary"]["net_flow"] == pytest.approx(100_000)


def test_invalid_transfer_creates_no_legs(app):
    bank_id, broker_id = _accounts(app)
    client = app.test_client()

    base = {"from_account_id": bank_id, "to_account_id": broker_id}
    cases = [
        ({**base, "to_account_id": bank_id}, 400, "same_account"),
        ({**base, "to_account_id": 9999}, 404, "account_not_found"),
        ({**base, "amount": 0}, 400, "validation_error"),
        ({**base, "amount": -100}, 400, "validation_error"),
    ]

    for overrides, status, error_code in cases:
        response = _transfer(client, overrides)
        assert response.status_code == status, overrides
        assert response.get_json()["error"] == error_code

    with app.app_context():
        assert Transaction.query.count() == 0


def test_cross_currency_transfer_requires_credited_amount(app):
    bank_id, broker_id = _accounts(app, bank_currency="TWD", broker_currency="USD")
    client = app.test_client()

    missing = _transfer(
        client, {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 32_000}
    )
    assert missing.status_code == 400
    assert missing.get_json()["error"] == "to_amount_required"

    response = _transfer(
        client,
        {
            "from_account_id": bank_id,
            "to_account_id": broker_id,
            "amount": 32_000,
            "to_amount": 1_000,
        },
    )
    assert response.status_code == 201

    out_leg, in_leg = response.get_json()["transactions"]
    assert (out_leg["currency"], out_leg["gross_amount"]) == ("TWD", pytest.approx(32_000))
    assert (in_leg["currency"], in_leg["gross_amount"]) == ("USD", pytest.approx(1_000))

    with app.app_context():
        assert Transaction.query.count() == 2
