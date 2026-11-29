from __future__ import annotations

from datetime import date

import pytest

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Account, FxRate, Instrument, Price, Transaction
from app.services.portfolio import build_net_worth_history, build_portfolio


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


def _txn(account, instrument=None, **kwargs):
    defaults = dict(
        account_id=account.id,
        instrument_id=instrument.id if instrument else None,
        quantity=0,
        price=0,
        gross_amount=0,
        fee=0,
        tax=0,
        currency=account.currency,
        fx_rate=1,
    )
    defaults.update(kwargs)
    return Transaction(**defaults)


def _seed():
    account = Account(name="A", currency="TWD")
    instrument = Instrument(
        symbol="X", name="X", asset_type="stock", currency="TWD", market="TW"
    )
    db.session.add_all([account, instrument])
    db.session.commit()
    db.session.add_all(
        [
            _txn(account, type="deposit", trade_date=date(2024, 1, 1), gross_amount=100_000),
            _txn(
                account,
                instrument,
                type="buy",
                trade_date=date(2024, 1, 2),
                quantity=100,
                price=100,
                gross_amount=10_000,
                fee=10,
            ),
            Price(instrument_id=instrument.id, date=date(2024, 1, 2), close=100, currency="TWD"),
            Price(instrument_id=instrument.id, date=date(2024, 3, 1), close=180, currency="TWD"),
            Price(instrument_id=instrument.id, date=date(2024, 4, 1), close=200, currency="TWD"),
        ]
    )
    db.session.commit()
    return account, instrument


def test_history_matches_summary_on_every_sampled_day(app):
    with app.app_context():
        _seed()
        result = build_net_worth_history(
            date(2024, 1, 1), date(2024, 4, 30), "TWD", "day"
        )

        assert result["from"] == "2024-01-01"
        assert result["to"] == "2024-04-30"
        assert result["interval"] == "day"
        assert len(result["points"]) == 121
        assert result["warnings"] == []

        points = {point["date"]: point for point in result["points"]}
        for day in (date(2024, 1, 1), date(2024, 2, 15), date(2024, 3, 15), date(2024, 4, 30)):
            summary = build_portfolio(day, "TWD")
            point = points[day.isoformat()]
            assert point["total_value"] == pytest.approx(summary["total_value"])
            assert point["securities_value"] == pytest.approx(summary["securities_value"])
            assert point["cash_value"] == pytest.approx(summary["cash_value"])


def test_history_week_and_month_use_last_day_in_bucket(app):
    with app.app_context():
        _seed()
        weekly = build_net_worth_history(
            date(2024, 1, 1), date(2024, 2, 29), "TWD", "week"
        )
        monthly = build_net_worth_history(
            date(2024, 1, 1), date(2024, 2, 29), "TWD", "month"
        )

        assert [point["date"] for point in weekly["points"]] == [
            "2024-01-07",
            "2024-01-14",
            "2024-01-21",
            "2024-01-28",
            "2024-02-04",
            "2024-02-11",
            "2024-02-18",
            "2024-02-25",
            "2024-02-29",
        ]
        assert [point["date"] for point in monthly["points"]] == [
            "2024-01-31",
            "2024-02-29",
        ]
        for point in weekly["points"] + monthly["points"]:
            day = date.fromisoformat(point["date"])
            assert point["total_value"] == pytest.approx(
                build_portfolio(day, "TWD")["total_value"]
            )


def test_history_clamps_start_to_earliest_transaction(app):
    with app.app_context():
        _seed()
        explicit = build_net_worth_history(
            date(2000, 1, 1), date(2024, 1, 31), "TWD", "month"
        )
        default = build_net_worth_history(None, date(2024, 1, 31), "TWD", "month")

        assert explicit["from"] == "2024-01-01"
        assert default["from"] == "2024-01-01"
        assert [point["date"] for point in explicit["points"]] == ["2024-01-31"]


def test_history_keeps_missing_price_and_fx_warnings(app):
    with app.app_context():
        account = Account(name="US", currency="USD")
        instrument = Instrument(
            symbol="VOO", name="VOO", asset_type="etf", currency="USD", market="US"
        )
        db.session.add_all([account, instrument])
        db.session.commit()
        db.session.add_all(
            [
                _txn(account, type="deposit", trade_date=date(2024, 1, 1), gross_amount=10_000),
                _txn(
                    account,
                    instrument,
                    type="buy",
                    trade_date=date(2024, 1, 2),
                    quantity=10,
                    price=500,
                    gross_amount=5_000,
                ),
            ]
        )
        db.session.commit()

        result = build_net_worth_history(
            date(2024, 1, 1), date(2024, 1, 31), "TWD", "month"
        )

        assert len(result["warnings"]) == 2
        assert any("尚無價格" in warning for warning in result["warnings"])
        assert any("缺少 USD/TWD 匯率" in warning for warning in result["warnings"])
        assert result["points"][-1]["total_value"] == pytest.approx(
            build_portfolio(date(2024, 1, 31), "TWD")["total_value"]
        )


def test_history_endpoint_and_validation(app):
    with app.app_context():
        _seed()
        client = app.test_client()

        assert client.get("/api/portfolio/history?from=bad").status_code == 400
        assert client.get("/api/portfolio/history?interval=year").status_code == 400
        assert (
            client.get("/api/portfolio/history?from=2024-02-01&to=2024-01-01").status_code
            == 400
        )

        response = client.get(
            "/api/portfolio/history?from=2024-01-01&to=2024-01-31&interval=month"
        )
        assert response.status_code == 200
        body = response.get_json()
        assert body["base_currency"] == "TWD"
        assert [point["date"] for point in body["points"]] == ["2024-01-31"]


def test_history_base_conversion_matches_summary(app):
    with app.app_context():
        account = Account(name="US", currency="USD")
        instrument = Instrument(
            symbol="VOO", name="VOO", asset_type="etf", currency="USD", market="US"
        )
        db.session.add_all([account, instrument])
        db.session.add(
            FxRate(
                base_currency="USD",
                quote_currency="TWD",
                date=date(2024, 1, 1),
                rate=32,
            )
        )
        db.session.commit()
        db.session.add_all(
            [
                _txn(account, type="deposit", trade_date=date(2024, 1, 1), gross_amount=10_000),
                _txn(
                    account,
                    instrument,
                    type="buy",
                    trade_date=date(2024, 1, 2),
                    quantity=10,
                    price=500,
                    gross_amount=5_000,
                ),
                Price(instrument_id=instrument.id, date=date(2024, 1, 31), close=600, currency="USD"),
            ]
        )
        db.session.commit()

        twd = build_net_worth_history(
            date(2024, 1, 1), date(2024, 1, 31), "TWD", "month"
        )
        usd = build_net_worth_history(
            date(2024, 1, 1), date(2024, 1, 31), "USD", "month"
        )

        assert twd["points"][-1]["total_value"] == pytest.approx(
            usd["points"][-1]["total_value"] * 32
        )
        assert twd["points"][-1]["total_value"] == pytest.approx(
            build_portfolio(date(2024, 1, 31), "TWD")["total_value"]
        )
