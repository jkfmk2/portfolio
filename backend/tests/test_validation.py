from datetime import date

import pytest

from app import create_app
from tests.config import TestConfigBase
from app.extensions import db
from app.models import Transaction


@pytest.fixture
def client(tmp_path):
    class TestConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'validation.db').as_posix()}"

    app = create_app(TestConfig, initialize=True)
    with app.app_context():
        client = app.test_client()
        client.post("/api/accounts", json={"name": "Broker"})
        client.post("/api/accounts", json={"name": "Bank"})
        client.post("/api/instruments", json={"symbol": "TEST"})
        yield client
        db.session.remove()
        db.engine.dispose()


def buy(**changes):
    return {
        "account_id": 1, "instrument_id": 1, "type": "buy",
        "trade_date": "2024-02-29", "quantity": 10, "price": 100, **changes,
    }


DATE_QUERIES = [
    ("/api/portfolio/summary", "date"),
    ("/api/portfolio/holdings", "date"),
    ("/api/portfolio/history", "from"),
    ("/api/portfolio/history", "to"),
    ("/api/reports/income", "from"),
    ("/api/reports/income", "to"),
    ("/api/reports/irr", "from"),
    ("/api/reports/irr", "to"),
    ("/api/transactions", "start"),
    ("/api/transactions", "end"),
]


@pytest.mark.parametrize("raw", [
    "", "garbage", "2023-02-29", "2024-13-01", "2024-02-30",
    "20240229", "2024-W09-4", "2024-02-29T00:00:00", " 2024-02-29",
    "0000-01-01", "10000-01-01",
])
def test_invalid_query_dates_are_never_ignored(client, raw):
    for path, field in DATE_QUERIES:
        response = client.get(path, query_string={field: raw})
        assert response.status_code == 400, (path, field, raw)
        assert response.json["error"] == "invalid_date"


@pytest.mark.parametrize("path,start,end", [
    ("/api/portfolio/history", "from", "to"),
    ("/api/reports/income", "from", "to"),
    ("/api/reports/irr", "from", "to"),
    ("/api/transactions", "start", "end"),
])
def test_reversed_ranges_have_one_error_code(client, path, start, end):
    response = client.get(path, query_string={start: "2024-03-01", end: "2024-02-29"})
    assert response.status_code == 400
    assert response.json["error"] == "invalid_date_range"


@pytest.mark.parametrize("path", [
    "/api/reports/income", "/api/reports/irr", "/api/portfolio/history",
])
@pytest.mark.parametrize("start,end", [
    ("0001-01-01", "0001-01-02"),
    ("9999-12-30", "9999-12-31"),
    ("1800-01-01", "2024-02-29"),
])
def test_extreme_report_ranges_are_rejected(client, path, start, end):
    response = client.get(path, query_string={"from": start, "to": end, "interval": "month"})
    assert response.status_code == 400
    assert response.json["error"] == "date_range_too_large"


def test_defaults_leap_day_and_inclusive_transaction_filter(client):
    created = client.post("/api/transactions", json=buy())
    assert created.status_code == 201
    for path, _ in DATE_QUERIES:
        assert client.get(path).status_code == 200
    for path in ("/api/portfolio/summary", "/api/portfolio/holdings"):
        response = client.get(path, query_string={"date": "2024-02-29"})
        assert response.status_code == 200
        assert response.json["as_of"] == "2024-02-29"
        assert client.get(path).json["as_of"] == date.today().isoformat()
    rows = client.get("/api/transactions?start=2024-02-29&end=2024-02-29").json
    assert rows["total"] == 1
    assert client.get("/api/transactions?start=2024-03-01").json["total"] == 0


@pytest.mark.parametrize("raw", ["", "2023-02-29", "20240229", 1709164800, "10000-01-01"])
def test_json_dates_match_query_date_errors(client, raw):
    response = client.post("/api/transactions", json=buy(trade_date=raw))
    assert response.status_code == 400
    assert response.json["error"] == "invalid_date"
    response = client.post("/api/transactions/transfer", json={
        "from_account_id": 1, "to_account_id": 2, "amount": 100, "trade_date": raw,
    })
    assert response.status_code == 400
    assert response.json["error"] == "invalid_date"
    assert Transaction.query.count() == 0


@pytest.mark.parametrize("path,payload", [
    ("/api/prices", {"instrument_id": 1, "date": "20240229", "close": 10}),
    ("/api/fx-rates", {
        "base_currency": "USD", "quote_currency": "TWD", "date": "20240229", "rate": 30,
    }),
    ("/api/instruments", {"symbol": "BAD-DATE", "maturity_date": "20240229"}),
])
def test_other_date_fields_use_the_same_calendar_format(client, path, payload):
    response = client.post(path, json=payload)
    assert response.status_code == 400
    assert response.json["error"] == "invalid_date"


@pytest.mark.parametrize("changes", [
    {"quantity": -1}, {"quantity": 0}, {"quantity": 1e-9},
    {"price": -1}, {"price": 0}, {"price": 1e-9},
    {"gross_amount": -1}, {"gross_amount": 0}, {"gross_amount": 1e16},
    {"quantity": 1e14}, {"price": 1e14},
    {"quantity": 1e10, "price": 1e10},  # derived gross exceeds Numeric capacity
    {"quantity": 0.000001, "price": 0.000001},  # gross would round to zero
    {"fee": 1e16}, {"fee": -1e16}, {"tax": 1e16}, {"tax": -1e16},
    {"fx_rate": -1}, {"fx_rate": 0}, {"fx_rate": 1e10}, {"fx_rate": 1e-12},
    {"price": "Infinity"}, {"fee": "NaN"}, {"tax": "-Infinity"},
    {"quantity": 1e308},
])
def test_invalid_trade_numbers_reject_create_and_patch_atomically(client, changes):
    response = client.post("/api/transactions", json=buy(**changes))
    assert response.status_code == 400
    assert response.json["error"] == "validation_error"
    assert Transaction.query.count() == 0

    created = client.post("/api/transactions", json=buy()).json
    response = client.patch(f"/api/transactions/{created['id']}", json=changes)
    assert response.status_code == 400
    assert response.json["error"] == "validation_error"
    assert client.get(f"/api/transactions/{created['id']}").json == created


@pytest.mark.parametrize("txn_type", [
    "dividend", "interest", "deposit", "withdraw", "transfer_in", "transfer_out",
])
def test_cash_types_require_positive_amount_and_no_units(client, txn_type):
    payload = {"account_id": 1, "type": txn_type, "trade_date": "2024-02-29"}
    for changes in (
        {}, {"gross_amount": 0}, {"gross_amount": -100},
        {"gross_amount": 100, "quantity": 1}, {"gross_amount": 100, "price": 1},
    ):
        response = client.post("/api/transactions", json={**payload, **changes})
        assert response.status_code == 400
    assert Transaction.query.count() == 0
    assert client.post("/api/transactions", json={**payload, "gross_amount": 100}).status_code == 201


def test_negative_fees_and_taxes_preserve_cash_and_cost_basis_on_edit(client):
    created = client.post("/api/transactions", json=buy(fee=-10, tax=-5)).json
    assert created["cash_flow"] == pytest.approx(-985)
    holding = client.get("/api/portfolio/summary?date=2024-02-29").json["holdings"][0]
    assert holding["avg_cost"] == pytest.approx(98.5)
    response = client.patch(f"/api/transactions/{created['id']}", json={"fee": -20, "tax": -10})
    assert response.status_code == 200
    assert response.json["cash_flow"] == pytest.approx(-970)
    sold = client.post("/api/transactions", json=buy(
        type="sell", trade_date="2024-03-01", fee=-2, tax=-1,
    ))
    assert sold.status_code == 201
    assert sold.json["cash_flow"] == pytest.approx(1003)


@pytest.mark.parametrize("txn_type", ["dividend", "interest"])
def test_income_keeps_signed_fees_and_taxes(client, txn_type):
    response = client.post("/api/transactions", json={
        "account_id": 1, "type": txn_type, "trade_date": "2024-02-29",
        "gross_amount": 100, "fee": -10, "tax": -5,
    })
    assert response.status_code == 201
    assert response.json["cash_flow"] == pytest.approx(115)
    txn_id = response.json["id"]
    response = client.patch(f"/api/transactions/{txn_id}", json={"gross_amount": -100})
    assert response.status_code == 400
    assert client.get(f"/api/transactions/{txn_id}").json["cash_flow"] == pytest.approx(115)


@pytest.mark.parametrize("txn_type", ["fee", "tax"])
def test_standalone_refunds_allow_negative_amounts(client, txn_type):
    payload = {"account_id": 1, "type": txn_type, "trade_date": "2024-02-29"}
    for changes in ({"gross_amount": -100}, {"gross_amount": 0, txn_type: -100}):
        response = client.post("/api/transactions", json={**payload, **changes})
        assert response.status_code == 201
        assert response.json["cash_flow"] == pytest.approx(100)
    assert client.post("/api/transactions", json=payload).status_code == 400


def test_reverse_split_keeps_cost_basis_and_requires_no_cash(client):
    assert client.post("/api/transactions", json=buy()).status_code == 201
    payload = buy(type="split", quantity=-5, price=0, trade_date="2024-03-01")
    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 201
    assert response.json["cash_flow"] is None
    holding = client.get("/api/portfolio/summary?date=2024-03-01").json["holdings"][0]
    assert holding["quantity"] == pytest.approx(5)
    assert holding["avg_cost"] == pytest.approx(200)
    for changes in ({"quantity": 0}, {"price": 1}, {"gross_amount": 100}, {"fee": -1}, {"tax": 1}):
        assert client.post("/api/transactions", json={**payload, **changes}).status_code == 400


@pytest.mark.parametrize("changes", [
    {"quantity": None}, {"gross_amount": None}, {"trade_date": None},
    {"type": None}, {"fee": None}, {"fx_rate": None},
    {"type": "deposit"},  # merged final state still has units
    {"trade_date": "2024-02-30"},
])
def test_partial_edit_validates_final_row_without_writing(client, changes):
    created = client.post("/api/transactions", json=buy()).json
    response = client.patch(f"/api/transactions/{created['id']}", json=changes)
    assert response.status_code == 400
    assert client.get(f"/api/transactions/{created['id']}").json == created


@pytest.mark.parametrize("bad_amount", [-1, 0, 1e-8, 1e16, "Infinity"])
def test_transfer_create_group_edit_and_single_leg_edit_share_amount_rules(client, bad_amount):
    payload = {"from_account_id": 1, "to_account_id": 2, "trade_date": "2024-02-29", "amount": 100}
    assert client.post("/api/transactions/transfer", json={**payload, "amount": bad_amount}).status_code == 400
    assert client.post("/api/transactions/transfer", json={**payload, "to_amount": bad_amount}).status_code == 400
    assert Transaction.query.count() == 0
    created = client.post("/api/transactions/transfer", json=payload).json["transactions"]
    group = created[0]["transfer_group_id"]
    assert client.patch(f"/api/transactions/transfer/{group}", json={
        **payload, "amount": bad_amount, "note": "must not be saved",
    }).status_code == 400
    assert client.patch(f"/api/transactions/{created[0]['id']}", json={
        "gross_amount": bad_amount, "note": "must not be saved",
    }).status_code == 400
    for leg in created:
        assert client.get(f"/api/transactions/{leg['id']}").json == leg


def test_transfer_cannot_silently_discard_fees_or_quantity(client):
    legs = client.post("/api/transactions/transfer", json={
        "from_account_id": 1, "to_account_id": 2, "trade_date": "2024-02-29", "amount": 100,
    }).json["transactions"]
    for changes in ({"fee": -10}, {"tax": 1}, {"quantity": 1}, {"price": 1}):
        assert client.patch(f"/api/transactions/{legs[0]['id']}", json=changes).status_code == 400
    for leg in legs:
        assert client.get(f"/api/transactions/{leg['id']}").json == leg


def test_valid_partial_edit_and_type_change_validate_merged_values(client):
    created = client.post("/api/transactions", json=buy(note="original")).json
    url = f"/api/transactions/{created['id']}"
    response = client.patch(url, json={"note": None, "quantity": 20, "price": 90})
    assert response.status_code == 200
    assert response.json["gross_amount"] == pytest.approx(1800)
    assert response.json["note"] is None
    response = client.patch(url, json={
        "type": "deposit", "instrument_id": None, "quantity": 0, "price": 0,
        "gross_amount": 100,
    })
    assert response.status_code == 200
    assert response.json["cash_flow"] == pytest.approx(100)


def test_large_finite_and_small_representable_values_are_accepted(client):
    for changes in (
        {"quantity": 1e12, "price": 1},
        {"quantity": 0.000001, "price": 100, "fx_rate": 0.00000001},
        {"quantity": 1, "price": 0.0001, "fee": -0.0001, "tax": -0.0001},
    ):
        response = client.post("/api/transactions", json=buy(**changes))
        assert response.status_code == 201, response.json
        assert response.json["quantity"] > 0
        assert response.json["gross_amount"] > 0
