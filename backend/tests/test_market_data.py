from __future__ import annotations

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Account, FxRate, Instrument, Price
from app.services import market_data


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


def _instrument(symbol: str, **kwargs):
    defaults = dict(
        symbol=symbol,
        name=symbol,
        asset_type="stock",
        currency="TWD",
        market="TW",
        exchange="TWSE",
    )
    defaults.update(kwargs)
    return Instrument(**defaults)


def _seed(app):
    with app.app_context():
        db.session.add_all(
            [
                Account(name="台幣帳戶", account_type="broker", currency="TWD"),
                _instrument("2330"),
                _instrument("6206", exchange="TPEX"),
                _instrument("AAPL", asset_type="etf", market="US", currency="USD", exchange="NASDAQ"),
                _instrument("VUSD", market="US", currency="USD", exchange="LSE1"),
                _instrument("IB01", market="US", currency="USD", exchange="LSE1"),
                _instrument("MISSING"),
                _instrument("CASH", asset_type="cash"),
                _instrument("OLD", is_active=False),
            ]
        )
        db.session.commit()


def _fake_fetch(url: str):
    if url == market_data.TWSE_URL:
        return [{"Date": "1151120", "Code": "2330", "ClosingPrice": "950.5"}]
    if url == market_data.TPEX_URL:
        return [{"Date": "1151120", "SecuritiesCompanyCode": "6206", "Close": "80.25"}]
    if "frankfurter" in url:
        return [{"date": "2026-11-20", "base": "USD", "quote": "TWD", "rate": 32.5}]
    if "chart/AAPL" in url:
        return {
            "chart": {
                "result": [
                    {
                        "timestamp": [1795185000],
                        "indicators": {"quote": [{"close": [240.5]}]},
                    }
                ]
            }
        }
    if "chart/VUSD.L" in url:
        return {
            "chart": {
                "result": [
                    {
                        "timestamp": [1795161600],
                        "indicators": {"quote": [{"close": [133.86]}]},
                    }
                ]
            }
        }
    if "chart/IB01.L" in url:
        return {
            "chart": {
                "result": [
                    {
                        "timestamp": [1795161600],
                        "indicators": {"quote": [{"close": [122.68]}]},
                    }
                ]
            }
        }
    if "chart/MISSING" in url:
        return {"chart": {"result": [{"indicators": {"quote": [{}]}}]}}
    if "yahoo" in url:
        return {"chart": {"result": []}}
    raise AssertionError(f"unexpected URL: {url}")


def test_update_market_data_endpoint(app, monkeypatch):
    monkeypatch.setattr(market_data, "fetch_json", _fake_fetch)
    _seed(app)
    client = app.test_client()

    response = client.post("/api/market/update")

    assert response.status_code == 200
    body = response.get_json()
    assert body["prices"]["total"] == 6
    assert body["prices"]["added"] == 5
    assert body["prices"]["skipped"] == 1
    assert body["fx_rates"]["added"] == 1
    assert body["errors"] == []

    with app.app_context():
        prices = {p.instrument.symbol: p for p in Price.query.all()}
        assert prices["2330"].source == "twse"
        assert prices["6206"].source == "tpex"
        assert prices["AAPL"].source == "yahoo"
        assert prices["VUSD"].source == "yahoo"
        assert prices["IB01"].source == "yahoo"
        assert float(prices["2330"].close) == 950.5
        assert float(prices["6206"].close) == 80.25
        assert float(prices["AAPL"].close) == 240.5
        assert float(prices["VUSD"].close) == 133.86
        assert float(prices["IB01"].close) == 122.68
        assert all(p.date.isoformat() == "2026-11-20" for p in prices.values())

        rate = FxRate.query.one()
        assert (rate.base_currency, rate.quote_currency) == ("USD", "TWD")
        assert float(rate.rate) == 32.5
        assert rate.source == "frankfurter"


def test_update_market_data_overwrites_manual_rows(app, monkeypatch):
    monkeypatch.setattr(market_data, "fetch_json", _fake_fetch)
    _seed(app)
    with app.app_context():
        instrument = Instrument.query.filter_by(symbol="2330").one()
        db.session.add(
            Price(
                instrument_id=instrument.id,
                date=market_data.date(2026, 11, 20),
                close=1,
                currency="TWD",
                source="manual",
            )
        )
        db.session.add(
            FxRate(
                base_currency="USD",
                quote_currency="TWD",
                date=market_data.date(2026, 11, 20),
                rate=1,
                source="manual",
            )
        )
        db.session.commit()

    client = app.test_client()
    response = client.post("/api/market/update")

    assert response.status_code == 200
    body = response.get_json()
    assert body["prices"]["updated"] == 1
    assert body["prices"]["added"] == 4
    assert body["fx_rates"]["updated"] == 1
    assert body["fx_rates"]["added"] == 0

    with app.app_context():
        price = (
            Price.query.join(Instrument)
            .filter(Instrument.symbol == "2330")
            .one()
        )
        assert float(price.close) == 950.5
        assert price.source == "twse"
        rate = FxRate.query.one()
        assert float(rate.rate) == 32.5
        assert rate.source == "frankfurter"
