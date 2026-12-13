"""Disposable backend for Playwright. Never load app.config or the user's .env."""
from datetime import date
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "backend"))

from flask import abort, jsonify, request
from sqlalchemy.pool import NullPool
from app import create_app
from app.extensions import db
from app.models import Account, FxRate, Instrument, Price, Setting
from app.api import market


def main():
    token = os.environ["PORTFOLIO_E2E_TOKEN"]
    if not token:
        raise RuntimeError("Playwright test token is required")
    with TemporaryDirectory(prefix="portfolio-e2e-") as directory:
        class TestConfig:
            TESTING = True
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{(Path(directory) / 'test.db').as_posix()}"
            SQLALCHEMY_TRACK_MODIFICATIONS = False
            SQLALCHEMY_ENGINE_OPTIONS = {"poolclass": NullPool}
            MAX_CONTENT_LENGTH = 1024 * 1024
            BASE_CURRENCY = "TWD"

        app = create_app(TestConfig, initialize=True)

        # E2E assertions never depend on live market services or outbound requests.
        def market_result():
            counts = dict(added=0, updated=0, skipped=0, total=0, skipped_items=[])
            return dict(updated_at="2026-12-13T12:00:00", prices=counts, fx_rates=counts, errors=[])

        market.update_market_data = market_result

        @app.get("/__e2e/health")
        def e2e_health():
            return jsonify(suite="portfolio-e2e")

        @app.post("/__e2e/reset")
        def reset():
            if request.headers.get("X-E2E-Token") != token:
                abort(403)
            db.session.remove()
            for table in reversed(db.metadata.sorted_tables):
                db.session.execute(table.delete())
            db.session.add(Setting(key="base_currency", value="TWD"))
            broker = Account(name="Test Broker", account_type="broker", currency="TWD")
            bank = Account(name="Test Bank", account_type="bank", currency="TWD")
            usd = Account(name="Test USD", account_type="bank", currency="USD")
            instrument = Instrument(symbol="TEST", name="Test Stock", currency="TWD", market="TW")
            db.session.add_all([broker, bank, usd, instrument])
            db.session.flush()
            db.session.add_all([
                Price(instrument_id=instrument.id, date=date(2024, 1, 1), close=100),
                FxRate(base_currency="USD", quote_currency="TWD", date=date(2024, 1, 1), rate=30),
            ])
            db.session.commit()
            return jsonify(broker=broker.id, bank=bank.id, usd=usd.id, instrument=instrument.id)

        try:
            app.run(host="127.0.0.1", port=5012, debug=False, use_reloader=False)
        finally:
            with app.app_context():
                db.session.remove()
                db.engine.dispose()


if __name__ == "__main__":
    main()
