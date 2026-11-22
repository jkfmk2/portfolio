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


def test_transfer_legs_share_group_id(app):
    _accounts(app)
    response = _transfer(client=app.test_client())

    out_leg, in_leg = response.get_json()["transactions"]
    assert out_leg["transfer_group_id"]
    assert out_leg["transfer_group_id"] == in_leg["transfer_group_id"]


def test_patch_one_leg_syncs_sibling_same_currency(app):
    bank_id, broker_id = _accounts(app)
    client = app.test_client()
    created = _transfer(client, {"amount": 20_000, "note": "原備註"})
    out_leg, in_leg = created.get_json()["transactions"]

    patched = client.patch(
        f"/api/transactions/{out_leg['id']}",
        json={
            "account_id": bank_id,
            "type": "transfer_out",
            "trade_date": "2024-03-05",
            "gross_amount": 25_000,
            "fee": 0,
            "tax": 0,
            "currency": "TWD",
            "note": "改過的備註",
            "instrument_id": None,
            "cash_account_id": None,
            "quantity": 0,
            "price": 0,
        },
    )
    assert patched.status_code == 200
    assert patched.get_json()["gross_amount"] == pytest.approx(25_000)

    sibling = client.get(f"/api/transactions/{in_leg['id']}").get_json()
    assert sibling["trade_date"] == "2024-03-05"
    assert sibling["note"] == "改過的備註"
    assert sibling["gross_amount"] == pytest.approx(25_000)

    # Cash stays balanced after the edit.
    portfolio = build_portfolio(date(2024, 3, 5), "TWD")
    cash = {row["account_id"]: row["amount"] for row in portfolio["cash_positions"]}
    assert cash[bank_id] == pytest.approx(-25_000)
    assert cash[broker_id] == pytest.approx(25_000)
    assert portfolio["total_value"] == pytest.approx(0)


def test_patch_cross_currency_amount_only_changes_edited_leg(app):
    bank_id, broker_id = _accounts(app, bank_currency="TWD", broker_currency="USD")
    client = app.test_client()
    created = _transfer(
        client, {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 32_000, "to_amount": 1_000}
    )
    out_leg, in_leg = created.get_json()["transactions"]

    patched = client.patch(
        f"/api/transactions/{out_leg['id']}",
        json={
            "account_id": bank_id,
            "type": "transfer_out",
            "trade_date": "2024-02-01",
            "gross_amount": 33_000,
            "currency": "TWD",
            "note": None,
        },
    )
    assert patched.status_code == 200
    assert patched.get_json()["gross_amount"] == pytest.approx(33_000)

    sibling = client.get(f"/api/transactions/{in_leg['id']}").get_json()
    assert sibling["gross_amount"] == pytest.approx(1_000)
    assert sibling["currency"] == "USD"


def test_patch_transfer_account_follows_currency_and_rejects_same_account(app):
    bank_id, broker_id = _accounts(app, bank_currency="TWD", broker_currency="USD")
    with app.app_context():
        other = Account(name="Other Bank", currency="TWD")
        db.session.add(other)
        db.session.commit()
        other_id = other.id

    client = app.test_client()
    created = _transfer(
        client, {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 32_000, "to_amount": 1_000}
    )
    out_leg, _ = created.get_json()["transactions"]

    # A wrong currency in the payload is corrected from the account.
    moved = client.patch(
        f"/api/transactions/{out_leg['id']}",
        json={"account_id": other_id, "type": "transfer_out", "gross_amount": 32_000, "currency": "USD"},
    )
    assert moved.status_code == 200
    assert moved.get_json()["account_id"] == other_id
    assert moved.get_json()["currency"] == "TWD"

    # Moving a leg onto the sibling's account would break the pair.
    clash = client.patch(
        f"/api/transactions/{out_leg['id']}",
        json={"account_id": broker_id, "type": "transfer_out"},
    )
    assert clash.status_code == 400
    assert clash.get_json()["error"] == "same_account"


def test_patch_transfer_type_is_rejected(app):
    _accounts(app)
    client = app.test_client()
    out_leg, _ = _transfer(client).get_json()["transactions"]

    response = client.patch(f"/api/transactions/{out_leg['id']}", json={"type": "deposit"})
    assert response.status_code == 400
    assert response.get_json()["error"] == "transfer_type_immutable"


def test_delete_one_leg_deletes_both(app):
    _accounts(app)
    client = app.test_client()
    out_leg, in_leg = _transfer(client).get_json()["transactions"]

    assert client.delete(f"/api/transactions/{out_leg['id']}").status_code == 204
    assert client.get(f"/api/transactions/{in_leg['id']}").status_code == 404
    with app.app_context():
        assert Transaction.query.count() == 0


def test_delete_standalone_transaction_leaves_transfer_pair(app):
    bank_id, broker_id = _accounts(app)
    client = app.test_client()
    deposit = client.post(
        "/api/transactions",
        json={
            "account_id": bank_id,
            "type": "deposit",
            "trade_date": "2024-01-01",
            "gross_amount": 100_000,
        },
    )
    deposit_id = deposit.get_json()["id"]
    _transfer(client)

    assert client.delete(f"/api/transactions/{deposit_id}").status_code == 204
    with app.app_context():
        assert Transaction.query.count() == 2


def _update_transfer(client, group_id, overrides=None):
    body = dict(
        from_account_id=1,
        to_account_id=2,
        trade_date="2024-04-10",
        amount=20_000,
    )
    body.update(overrides or {})
    return client.patch(f"/api/transactions/transfer/{group_id}", json=body)


def test_group_patch_updates_both_legs_same_currency(app):
    bank_id, broker_id = _accounts(app)
    client = app.test_client()
    out_leg, in_leg = _transfer(client, {"note": "原備註"}).get_json()["transactions"]

    response = _update_transfer(
        client,
        out_leg["transfer_group_id"],
        {
            "from_account_id": bank_id,
            "to_account_id": broker_id,
            "trade_date": "2024-04-10",
            "amount": 25_000,
            "note": "一起改",
        },
    )

    assert response.status_code == 200
    updated_out, updated_in = response.get_json()["transactions"]
    for leg, expected_type, expected_account, cash_flow in (
        (updated_out, "transfer_out", bank_id, -25_000),
        (updated_in, "transfer_in", broker_id, 25_000),
    ):
        assert leg["id"] in (out_leg["id"], in_leg["id"])
        assert leg["type"] == expected_type
        assert leg["account_id"] == expected_account
        assert leg["trade_date"] == "2024-04-10"
        assert leg["gross_amount"] == pytest.approx(25_000)
        assert leg["cash_flow"] == pytest.approx(cash_flow)
        assert leg["note"] == "一起改"
        assert leg["currency"] == "TWD"

    portfolio = build_portfolio(date(2024, 4, 10), "TWD")
    cash = {row["account_id"]: row["amount"] for row in portfolio["cash_positions"]}
    assert cash[bank_id] == pytest.approx(-25_000)
    assert cash[broker_id] == pytest.approx(25_000)


def test_group_patch_updates_both_amounts_cross_currency(app):
    bank_id, broker_id = _accounts(app, bank_currency="TWD", broker_currency="USD")
    client = app.test_client()
    out_leg, in_leg = _transfer(
        client, {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 32_000, "to_amount": 1_000}
    ).get_json()["transactions"]

    response = _update_transfer(
        client,
        in_leg["transfer_group_id"],
        {
            "from_account_id": bank_id,
            "to_account_id": broker_id,
            "amount": 33_000,
            "to_amount": 1_050,
        },
    )

    assert response.status_code == 200
    updated_out, updated_in = response.get_json()["transactions"]
    assert updated_out["id"] == out_leg["id"]
    assert updated_in["id"] == in_leg["id"]
    assert updated_out["gross_amount"] == pytest.approx(33_000)
    assert updated_out["currency"] == "TWD"
    assert updated_in["gross_amount"] == pytest.approx(1_050)
    assert updated_in["currency"] == "USD"

    missing_to_amount = _update_transfer(
        client,
        in_leg["transfer_group_id"],
        {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 34_000},
    )
    assert missing_to_amount.status_code == 400
    assert missing_to_amount.get_json()["error"] == "to_amount_required"

    unchanged = client.get(f"/api/transactions/{out_leg['id']}").get_json()
    assert unchanged["gross_amount"] == pytest.approx(33_000)


def test_group_patch_rejects_invalid_payloads_and_missing_group(app):
    bank_id, broker_id = _accounts(app, bank_currency="TWD", broker_currency="USD")
    client = app.test_client()
    out_leg, in_leg = _transfer(
        client, {"from_account_id": bank_id, "to_account_id": broker_id, "amount": 32_000, "to_amount": 1_000}
    ).get_json()["transactions"]
    group_id = out_leg["transfer_group_id"]

    cases = [
        ({"from_account_id": bank_id, "to_account_id": bank_id, "amount": 20_000}, 400, "same_account"),
        ({"from_account_id": 9999, "to_account_id": broker_id, "amount": 20_000}, 404, "account_not_found"),
        ({"from_account_id": bank_id, "to_account_id": broker_id, "amount": 0}, 400, "validation_error"),
    ]
    for overrides, status, error_code in cases:
        response = _update_transfer(client, group_id, overrides)
        assert response.status_code == status, overrides
        assert response.get_json()["error"] == error_code

    missing = _update_transfer(client, "not-a-group", {"amount": 20_000})
    assert missing.status_code == 404
    assert missing.get_json()["error"] == "transfer_group_not_found"

    with app.app_context():
        assert Transaction.query.count() == 2
    assert client.get(f"/api/transactions/{in_leg['id']}").get_json()["gross_amount"] == pytest.approx(1_000)


def test_list_transactions_can_filter_by_transfer_group(app):
    _accounts(app)
    client = app.test_client()
    out_leg, in_leg = _transfer(client).get_json()["transactions"]
    group_id = out_leg["transfer_group_id"]

    response = client.get(f"/api/transactions?transfer_group_id={group_id}")

    assert response.status_code == 200
    body = response.get_json()
    assert body["total"] == 2
    assert {item["id"] for item in body["items"]} == {out_leg["id"], in_leg["id"]}

