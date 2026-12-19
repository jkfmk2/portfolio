import pytest

from app import create_app
from tests.config import TestConfigBase


@pytest.fixture()
def client(tmp_path):
    class TestConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{(tmp_path / 'bonds.db').as_posix()}"
    app = create_app(TestConfig, initialize=True)
    with app.test_client() as client:
        yield client


def setup_bond(client):
    account = client.post("/api/accounts", json={"name": "Broker", "currency": "USD"}).json["id"]
    bank = client.post("/api/accounts", json={"name": "Bank", "currency": "USD"}).json["id"]
    result = client.post("/api/instruments", json={
        "symbol": "912797XK8", "asset_type": "bond", "currency": "USD", "market": "US",
        "bond_kind": "zero_coupon", "quote_convention": "percent", "face_value": 1000,
        "maturity_date": "2027-03-30", "cusip": "912797XK8", "day_count": "Act/360",
    })
    assert result.status_code == 201, result.json
    assert result.json["coupon_rate"] == 0
    client.post("/api/transactions", json={
        "account_id": bank, "type": "deposit", "trade_date": "2026-12-01", "gross_amount": 10000,
    })
    trade = dict(account_id=account, cash_account_id=bank, instrument_id=result.json["id"],
                 type="buy", trade_date="2026-12-01", nominal_amount="10000", bond_quote="98.595139")
    buy = client.post("/api/transactions", json=trade)
    assert buy.status_code == 201, buy.json
    return trade, buy.json


def summary(client, day):
    return client.get(f"/api/portfolio/summary?date={day}&base=USD").json


def test_bond_lifecycle_and_idempotency(client):
    trade, buy = setup_bond(client)
    assert buy["quantity"] == 10
    assert buy["price"] == pytest.approx(985.95139)
    assert buy["gross_amount"] == pytest.approx(9859.5139)
    price = client.post("/api/prices", json={
        "instrument_id": trade["instrument_id"], "date": "2026-12-19", "bond_quote": "98.774583",
    })
    assert price.status_code == 201
    assert price.json["close"] == pytest.approx(987.74583)
    before = summary(client, "2026-12-19")
    assert before["holdings"][0]["market_value"] == pytest.approx(9877.46)
    redemption = {**trade, "type": "redeem", "trade_date": "2027-03-30", "bond_quote": "100",
                  "external_id": "redemption-1"}
    result = client.post("/api/transactions", json=redemption)
    assert result.status_code == 201, result.json
    retry = client.post("/api/transactions", json=redemption)
    assert retry.status_code == 200, retry.json
    assert retry.json["id"] == result.json["id"]
    assert client.post("/api/transactions", json={**redemption, "external_id": "another"}).status_code == 409
    after = summary(client, "2027-03-30")
    assert after["holdings"] == []
    assert after["realized_pnl"] == pytest.approx(140.49)
    assert after["income"] == 0
    assert after["cash_positions"][0]["account_id"] == trade["cash_account_id"]
    assert after["cash_positions"][0]["amount"] == pytest.approx(10140.49)
    report = client.get("/api/reports/income?from=2027-03-01&to=2027-03-30&base=USD").json
    assert report["totals"]["realized_pnl"] == after["realized_pnl"]
    assert report["realized"][0]["category"] == "債券到期損益"
    scoped = client.get(f"/api/portfolio/summary?date=2027-03-30&base=USD&account_id={trade['account_id']}").json
    assert scoped["cash_value"] == 0
    assert scoped["realized_pnl"] == after["realized_pnl"]
    irr = client.get("/api/reports/irr?from=2026-12-01&to=2027-03-30&base=USD").json
    assert len(irr["flows"]) == 1
    assert irr["flows"][0]["type"] == "deposit"
    assert summary(client, "2026-12-19") == before
    assert client.delete(f"/api/transactions/{buy['id']}").status_code == 409
    assert client.delete(f"/api/transactions/{result.json['id']}").status_code == 204
    assert summary(client, "2027-03-30")["holdings"][0]["quantity"] == 10


def test_partial_sale_edit_and_validation(client):
    trade, buy = setup_bond(client)
    sale = client.post("/api/transactions", json={
        **trade, "type": "sell", "trade_date": "2027-02-01", "nominal_amount": 4000, "bond_quote": 99,
    })
    assert sale.status_code == 201
    redemption = {**trade, "type": "redeem", "trade_date": "2027-03-30", "bond_quote": 100}
    assert client.post("/api/transactions", json=redemption).status_code == 409
    redemption["nominal_amount"] = 6000
    assert client.post("/api/transactions", json={**redemption, "trade_date": "2027-03-29"}).status_code == 409
    assert client.post("/api/transactions", json={**redemption, "bond_quote": 99}).status_code == 409
    result = client.post("/api/transactions", json=redemption)
    assert result.status_code == 201
    assert client.patch(f"/api/transactions/{buy['id']}", json={"nominal_amount": 9000, "bond_quote": 98}).status_code == 409
    assert client.patch(f"/api/transactions/{result.json['id']}", json={"fee": 2}).status_code == 200
    assert client.patch(f"/api/instruments/{trade['instrument_id']}", json={"face_value": 100}).status_code == 409
    assert client.patch(f"/api/instruments/{trade['instrument_id']}", json={"name": "Treasury"}).status_code == 200
    assert client.post("/api/transactions", json={**trade, "nominal_amount": "NaN"}).status_code == 400


def test_concurrent_redemption_retries_are_one_transaction(client):
    from concurrent.futures import ThreadPoolExecutor
    trade, _ = setup_bond(client)
    payload = {**trade, "type": "redeem", "trade_date": "2027-03-30", "bond_quote": 100,
               "nominal_amount": 4000, "fee": 0.13, "external_id": "same-request"}
    app = client.application

    def submit():
        with app.test_client() as other:
            result = other.post("/api/transactions", json=payload)
            return result.status_code, result.json

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    assert sorted(status for status, _ in results) == [200, 201], results
    assert results[0][1]["id"] == results[1][1]["id"]
    assert summary(client, "2027-03-30")["holdings"][0]["quantity"] == 6


def test_rejects_conflicting_redemption_amount_and_extreme_quotes(client):
    trade, _ = setup_bond(client)
    direct = {k: v for k, v in trade.items() if k not in ("nominal_amount", "bond_quote")}
    result = client.post("/api/transactions", json={
        **direct, "type": "redeem", "trade_date": "2027-03-30",
        "quantity": 10, "price": 1000, "gross_amount": 1,
    })
    assert result.status_code == 409
    assert client.post("/api/prices", json={
        "instrument_id": trade["instrument_id"], "date": "2026-12-19", "bond_quote": "99999999999999",
    }).status_code == 400
    assert summary(client, "2027-03-30")["holdings"][0]["quantity"] == 10
