from __future__ import annotations

from datetime import date

import click
from flask import current_app
from flask.cli import with_appcontext

from .extensions import db


def register_cli(app) -> None:
    app.cli.add_command(init_db)
    app.cli.add_command(seed_demo)
    app.cli.add_command(reset_db)
    app.cli.add_command(update_market)
    app.cli.add_command(backfill_market)


def _cli_date(value: str | None, option: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise click.BadParameter("日期格式須為 YYYY-MM-DD", param_hint=option) from None


@click.command("init-db")
@with_appcontext
def init_db() -> None:
    """Compatibility alias; new databases use schema_tool.py init before app startup."""
    from .schema import require_current

    require_current(db.engine)
    click.echo("Database schema is current.")


@click.command("reset-db")
@click.confirmation_option(prompt="This will delete ALL local data. Continue?")
@with_appcontext
def reset_db() -> None:
    """Drop every table and recreate an empty database."""
    from .schema import initialize_database

    db.session.remove()
    db.drop_all()
    with db.engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    initialize_database(db.engine, current_app.config["BASE_CURRENCY"])
    click.echo("Database reset.")


@click.command("seed-demo")
@with_appcontext
def seed_demo() -> None:
    """Load a small demo portfolio so the UI is not empty."""
    from .models import Account, FxRate, Instrument, Price, Transaction

    if Account.query.count():
        click.echo("Accounts already exist. Run `flask reset-db` first if you want demo data.")
        return

    accounts = {
        "tw_broker": Account(name="玉山證券", broker="玉山", account_type="broker", currency="TWD"),
        "us_broker": Account(name="Firstrade", broker="Firstrade", account_type="broker", currency="USD"),
        "tw_cash": Account(name="台幣現金", broker="國泰世華", account_type="bank", currency="TWD"),
        "us_cash": Account(name="美元現金", broker="國泰世華", account_type="bank", currency="USD"),
    }
    db.session.add_all(accounts.values())

    instruments = {
        "2330": Instrument(
            symbol="2330", name="台積電", asset_type="stock", currency="TWD",
            region="tw", market="TW", exchange="TWSE",
        ),
        "0050": Instrument(
            symbol="0050", name="元大台灣50", asset_type="etf", currency="TWD",
            region="tw", market="TW", exchange="TWSE",
        ),
        "VOO": Instrument(
            symbol="VOO", name="Vanguard S&P 500 ETF", asset_type="etf", currency="USD",
            region="us", market="US", exchange="NYSEARCA",
        ),
        "AAPL": Instrument(
            symbol="AAPL", name="Apple Inc.", asset_type="stock", currency="USD",
            region="us", market="US", exchange="NASDAQ",
        ),
        "US10Y": Instrument(
            symbol="US10Y-2033", name="美國公債 4.5% 2033", asset_type="bond",
            currency="USD", market="US", face_value=1000, coupon_rate=4.5,
            coupon_frequency=2, maturity_date=date(2033, 11, 15), credit_rating="AA+",
        ),
    }
    db.session.add_all(instruments.values())
    db.session.flush()

    def txn(account, txn_type, trade_date, *, instrument=None, cash_account=None,
            quantity=0, price=0, gross=None, fee=0, tax=0, currency=None, note=None):
        return Transaction(
            account_id=account.id,
            cash_account_id=cash_account.id if cash_account else None,
            instrument_id=instrument.id if instrument else None,
            type=txn_type,
            trade_date=trade_date,
            quantity=quantity,
            price=price,
            gross_amount=gross if gross is not None else quantity * price,
            fee=fee,
            tax=tax,
            currency=currency or (instrument.currency if instrument else account.currency),
            fx_rate=1,
            note=note,
        )

    db.session.add_all(
        [
            txn(accounts["tw_broker"], "deposit", date(2024, 1, 2), gross=1_000_000, note="初始入金"),
            txn(
                accounts["tw_broker"], "buy", date(2024, 1, 15),
                instrument=instruments["2330"], cash_account=accounts["tw_cash"],
                quantity=1000, price=600, fee=100, note="由台幣現金交割",
            ),
            txn(accounts["tw_broker"], "buy", date(2024, 2, 1), instrument=instruments["0050"], quantity=2000, price=130, fee=100),
            txn(accounts["tw_broker"], "dividend", date(2024, 8, 1), instrument=instruments["0050"], gross=3000),
            txn(accounts["tw_cash"], "deposit", date(2024, 1, 5), gross=1_000_000),
            txn(accounts["us_cash"], "deposit", date(2024, 1, 5), gross=20_000),
            txn(accounts["us_broker"], "deposit", date(2024, 1, 8), gross=80_000, note="電匯入金"),
            txn(accounts["us_broker"], "buy", date(2024, 3, 1), instrument=instruments["VOO"], quantity=100, price=480),
            txn(accounts["us_broker"], "buy", date(2024, 6, 15), instrument=instruments["US10Y"], quantity=10, price=980),
            txn(accounts["us_broker"], "interest", date(2024, 9, 15), instrument=instruments["US10Y"], gross=225),
            txn(accounts["us_broker"], "buy", date(2024, 11, 1), instrument=instruments["AAPL"], quantity=20, price=220, fee=1),
            txn(accounts["us_broker"], "dividend", date(2024, 11, 15), instrument=instruments["AAPL"], gross=5),
        ]
    )

    db.session.add_all(
        [
            Price(instrument_id=instruments["2330"].id, date=date(2026, 6, 30), close=950, currency="TWD"),
            Price(instrument_id=instruments["0050"].id, date=date(2026, 6, 30), close=195, currency="TWD"),
            Price(instrument_id=instruments["VOO"].id, date=date(2026, 6, 30), close=560, currency="USD"),
            Price(instrument_id=instruments["AAPL"].id, date=date(2026, 6, 30), close=240, currency="USD"),
            Price(instrument_id=instruments["US10Y"].id, date=date(2026, 6, 30), close=970, currency="USD"),
            FxRate(
                base_currency="USD", quote_currency="TWD",
                date=date(2026, 6, 30), rate=31.5, source="manual",
            ),
        ]
    )

    db.session.commit()
    click.echo("Demo portfolio loaded.")


@click.command("update-market")
@with_appcontext
def update_market() -> None:
    """Fetch the latest market prices and FX rates."""
    from .services.market_data import update_market_data

    result = update_market_data()
    prices = result["prices"]
    fx_rates = result["fx_rates"]
    click.echo(
        "Market data updated: "
        f"prices {prices['added']} added / {prices['updated']} updated, "
        f"fx {fx_rates['added']} added / {fx_rates['updated']} updated, "
        f"{prices['skipped'] + fx_rates['skipped']} skipped."
    )
    for message in result["errors"]:
        click.echo(f"  ! {message}", err=True)


@click.command("backfill-market")
@click.option("--from", "start", help="起始日期 YYYY-MM-DD；預設為最早交易日期。")
@click.option("--to", "end", help="迄日 YYYY-MM-DD；預設為今天。")
@click.option("--overwrite", is_flag=True, help="覆蓋同日期既有資料；預設只補缺漏。")
@with_appcontext
def backfill_market(start: str | None, end: str | None, overwrite: bool) -> None:
    """Backfill historical daily prices and FX rates into the existing tables."""
    from .models import Transaction
    from .services.market_data import backfill_market_data

    start_date = _cli_date(start, "--from") or db.session.execute(
        db.select(db.func.min(Transaction.trade_date))
    ).scalar()
    if start_date is None:
        click.echo("找不到交易紀錄，請用 --from 指定起始日期。", err=True)
        raise SystemExit(1)
    end_date = _cli_date(end, "--to") or date.today()
    if start_date > end_date:
        click.echo("--from 不可晚於 --to。", err=True)
        raise SystemExit(1)

    mode = "覆蓋既有資料" if overwrite else "只補缺漏"
    click.echo(f"回補歷史資料：{start_date} ～ {end_date}（{mode}）...")
    result = backfill_market_data(start_date, end_date, overwrite=overwrite)
    prices = result["prices"]
    fx_rates = result["fx_rates"]
    click.echo(
        "回補完成: "
        f"prices {prices['added']} added / {prices['updated']} updated / "
        f"{prices['existing']} existing / {prices['skipped']} skipped, "
        f"fx {fx_rates['added']} added / {fx_rates['updated']} updated / "
        f"{fx_rates['existing']} existing / {fx_rates['skipped']} skipped."
    )
    for message in result["errors"]:
        click.echo(f"  ! {message}", err=True)
