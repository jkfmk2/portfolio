from __future__ import annotations

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Instrument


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


def _instrument(symbol="2330", market="TW", **kwargs):
    defaults = dict(
        symbol=symbol, name=symbol, asset_type="stock", currency="TWD", market=market
    )
    defaults.update(kwargs)
    return Instrument(**defaults)


def test_update_instrument_fields(app):
    client = app.test_client()
    with app.app_context():
        db.session.add(_instrument())
        db.session.commit()

    response = client.patch(
        "/api/instruments/1",
        json={
            "symbol": "voo",
            "name": "Vanguard S&P 500",
            "asset_type": "etf",
            "market": "US",
            "currency": "usd",
            "exchange": "NYSE",
            "note": "核心持股",
        },
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["symbol"] == "VOO"
    assert body["name"] == "Vanguard S&P 500"
    assert body["asset_type"] == "etf"
    assert body["market"] == "US"
    assert body["currency"] == "USD"
    assert body["exchange"] == "NYSE"
    assert body["note"] == "核心持股"


def test_update_instrument_clears_bond_fields(app):
    client = app.test_client()
    with app.app_context():
        db.session.add(
            _instrument(
                symbol="US10Y",
                asset_type="bond",
                face_value=1000,
                coupon_rate=4.5,
                coupon_frequency=2,
                isin="US0000000010",
            )
        )
        db.session.commit()

    response = client.patch(
        "/api/instruments/1",
        json={
            "asset_type": "stock",
            "face_value": None,
            "coupon_rate": None,
            "coupon_frequency": None,
            "isin": None,
        },
    )

    assert response.status_code == 200
    body = response.get_json()
    assert body["asset_type"] == "stock"
    assert body["face_value"] is None
    assert body["coupon_rate"] is None
    assert body["coupon_frequency"] is None
    assert body["isin"] is None


def test_update_instrument_rejects_duplicate_symbol_market(app):
    client = app.test_client()
    with app.app_context():
        db.session.add_all(
            [_instrument(symbol="2330", market="TW"), _instrument(symbol="2317", market="TW")]
        )
        db.session.commit()

    response = client.patch("/api/instruments/2", json={"symbol": "2330"})

    assert response.status_code == 409
    assert response.get_json()["error"] == "instrument_already_exists"

    with app.app_context():
        assert db.session.get(Instrument, 2).symbol == "2317"


def test_update_missing_instrument_returns_404(app):
    client = app.test_client()
    response = client.patch("/api/instruments/999", json={"name": "X"})
    assert response.status_code == 404
    assert response.get_json()["error"] == "instrument_not_found"
