from datetime import date
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.engine import URL
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import create_app
from tests.config import TestConfigBase
from app.extensions import db
from app.models import Account, FxRate, Instrument, Price, Setting, Transaction
from app import schema
from encrypt_db import verify_encrypted

TEST_KEY = "migration test ' 密碼"
MODELS = (Account, Instrument, Transaction, Price, FxRate, Setting)
BOND_COLUMNS = {"bond_kind", "quote_convention", "cusip", "day_count", "issue_quote"}


@pytest.fixture(params=["sqlite", "sqlite+pysqlcipher"], ids=["plain", "encrypted"])
def engine(request, tmp_path):
    url = URL.create(request.param, database=str(tmp_path / "portfolio.db"),
                     password=TEST_KEY if request.param.endswith("pysqlcipher") else None)
    result = create_engine(url)
    yield result
    result.dispose()


def legacy_database(engine):
    """Reproduce the former create_all schema, independent of the migration."""
    db.metadata.create_all(engine)
    with Session(engine) as session:
        bank = Account(name="Bank", account_type="bank")
        broker = Account(name="Broker")
        instrument = Instrument(symbol="TEST", name="Preserved", asset_class="stock", region="tw")
        session.add_all([bank, broker, instrument])
        session.flush()
        session.add_all([
            Setting(key="base_currency", value="USD"),
            Transaction(account_id=broker.id, cash_account_id=bank.id, instrument_id=instrument.id,
                        type="buy", trade_date=date(2024, 1, 2), quantity=10, price=100,
                        gross_amount=1000, fee=-5, tax=-1, note="Keep this note"),
            Transaction(account_id=bank.id, type="transfer_out", trade_date=date(2024, 1, 3),
                        gross_amount=100, transfer_group_id="preserved-pair"),
            Transaction(account_id=broker.id, type="transfer_in", trade_date=date(2024, 1, 3),
                        gross_amount=100, transfer_group_id="preserved-pair"),
            Price(instrument_id=instrument.id, date=date(2024, 1, 2), close=120),
            FxRate(base_currency="USD", quote_currency="TWD", date=date(2024, 1, 2), rate=31.5),
        ])
        session.commit()
    # Reconstruct the pre-bond legacy shape after inserting the fixture rows.
    with engine.begin() as connection:
        for column in BOND_COLUMNS:
            connection.exec_driver_sql(f"ALTER TABLE instruments DROP COLUMN {column}")


def rows(engine):
    with engine.connect() as connection:
        return {
            model.__tablename__: connection.execute(
                select(*[c for c in model.__table__.columns if c.name not in BOND_COLUMNS]).order_by(*model.__table__.primary_key)
            ).all()
            for model in MODELS
        }


def assert_encryption(engine):
    if engine.dialect.driver == "pysqlcipher":
        path = Path(engine.url.database)
        verify_encrypted(path, TEST_KEY)
        with sqlite3.connect(path) as connection:
            with pytest.raises(sqlite3.DatabaseError):
                connection.execute("SELECT * FROM accounts").fetchall()
        assert b"Keep this note" not in path.read_bytes()


def config_for(engine):
    class TestConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = engine.url

    return TestConfig


def test_fresh_initialization_matches_models_and_is_repeatable(engine):
    schema.initialize_database(engine, "USD")
    assert schema.database_status(engine)["state"] == "current"
    with engine.connect() as connection:
        actual = schema.schema_signature(connection)
        assert connection.exec_driver_sql("SELECT value FROM settings").scalar() == "USD"
    comparison = create_engine("sqlite:///:memory:")
    try:
        db.metadata.create_all(comparison)
        with comparison.connect() as connection:
            assert actual == schema.schema_signature(connection)
    finally:
        comparison.dispose()
    before = rows(engine)
    schema.initialize_database(engine, "TWD")
    schema.upgrade_database(engine)
    assert rows(engine) == before
    assert_encryption(engine)


def test_legacy_baseline_preserves_all_data_and_existing_settings(engine):
    legacy_database(engine)
    before = rows(engine)
    assert schema.database_status(engine)["state"] == "legacy"
    with pytest.raises(schema.SchemaError, match="baseline"):
        schema.require_current(engine)
    with pytest.raises(schema.SchemaError):
        schema.initialize_database(engine)
    with pytest.raises(schema.SchemaError):
        schema.upgrade_database(engine)
    with engine.connect() as connection:
        assert "alembic_version" not in inspect(connection).get_table_names()
    schema.baseline_database(engine)
    schema.baseline_database(engine)
    schema.upgrade_database(engine)
    assert schema.database_status(engine)["revision"] == "0002_bonds"
    assert rows(engine) == before
    assert_encryption(engine)


def test_bond_upgrade_preserves_legacy_units_prices_and_nullable_metadata(engine):
    legacy_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "UPDATE instruments SET asset_type='bond', face_value=1000, coupon_rate=0, maturity_date='2027-03-30'"
        )
    before = rows(engine)
    schema.baseline_database(engine)
    schema.upgrade_database(engine)
    assert rows(engine) == before
    with engine.connect() as connection:
        assert connection.exec_driver_sql(
            "SELECT bond_kind, quote_convention, cusip, day_count, issue_quote FROM instruments"
        ).first() == (None, None, None, None, None)


@pytest.mark.filterwarnings("ignore:Skipped unsupported reflection of expression-based index")
@pytest.mark.parametrize("ddl", [
    "ALTER TABLE transactions DROP COLUMN transfer_group_id",
    "ALTER TABLE accounts ADD COLUMN unexpected TEXT",
    "CREATE TABLE surprise (id INTEGER PRIMARY KEY)",
    "CREATE INDEX unexpected_expression ON accounts(lower(name))",
    "CREATE VIEW unexpected_view AS SELECT id FROM accounts",
    "CREATE TRIGGER unexpected_trigger AFTER INSERT ON accounts BEGIN SELECT 1; END",
    "DROP TABLE prices",
])
def test_unknown_legacy_structure_is_never_stamped(engine, ddl):
    legacy_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(ddl)
    with pytest.raises(schema.SchemaError, match="does not match"):
        schema.baseline_database(engine)
    with engine.connect() as connection:
        assert "alembic_version" not in inspect(connection).get_table_names()


def test_wrong_constraints_and_column_types_are_rejected(engine):
    legacy_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP TABLE fx_rates")
        # Same names, but wrong Numeric precision and missing unique constraint.
        connection.exec_driver_sql("""CREATE TABLE fx_rates (
            id INTEGER NOT NULL PRIMARY KEY, base_currency VARCHAR(3) NOT NULL,
            quote_currency VARCHAR(3) NOT NULL, date DATE NOT NULL,
            rate NUMERIC(20, 4) NOT NULL, source VARCHAR(32) NOT NULL,
            created_at DATETIME NOT NULL)""")
    with pytest.raises(schema.SchemaError, match="fx_rates"):
        schema.baseline_database(engine)


def test_startup_checks_schema_without_initializing_or_stamping(engine):
    with pytest.raises(schema.SchemaError, match="missing"):
        create_app(config_for(engine))
    assert not Path(engine.url.database).exists()
    legacy_database(engine)
    before = rows(engine)
    with pytest.raises(schema.SchemaError, match="baseline"):
        create_app(config_for(engine))
    assert rows(engine) == before
    with engine.connect() as connection:
        assert "alembic_version" not in inspect(connection).get_table_names()
    schema.baseline_database(engine)
    schema.upgrade_database(engine)
    app = create_app(config_for(engine))
    assert app.test_client().get("/api/accounts").status_code == 200
    assert rows(engine) == before
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


@pytest.mark.parametrize("version", ["future_unknown_revision", None])
def test_unknown_or_missing_version_row_is_not_repaired(engine, version):
    schema.initialize_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("DELETE FROM alembic_version")
        if version:
            connection.exec_driver_sql("INSERT INTO alembic_version VALUES (?)", (version,))
    with pytest.raises(schema.SchemaError, match="revision"):
        schema.upgrade_database(engine)
    with pytest.raises(schema.SchemaError, match="revision"):
        schema.require_current(engine)


@pytest.fixture
def future_migration(tmp_path, monkeypatch):
    directory = tmp_path / "migrations"
    shutil.copytree(schema.MIGRATIONS, directory)
    monkeypatch.setattr(schema, "MIGRATIONS", directory)
    schema._expected_schema.cache_clear()

    def add(*, fail=False):
        body = """
from alembic import op
import sqlalchemy as sa
revision = "0002_test"
down_revision = "0002_bonds"
branch_labels = None
depends_on = None
def upgrade():
    with op.batch_alter_table("accounts", recreate="always") as batch:
        batch.add_column(sa.Column("migration_note", sa.Text()))
    op.create_table("migration_probe", sa.Column("id", sa.Integer(), primary_key=True))
"""
        if fail:
            body += """
    op.execute("UPDATE accounts SET name = 'must roll back'")
    op.execute("INSERT INTO table_that_does_not_exist VALUES (1)")
"""
        (directory / "versions" / "0002_test.py").write_text(body, encoding="utf-8")
        schema._expected_schema.cache_clear()

    yield add
    schema._expected_schema.cache_clear()


def test_upgrade_applies_next_revision_to_copy_without_losing_data(engine, future_migration, tmp_path):
    legacy_database(engine)
    schema.baseline_database(engine)
    before = rows(engine)
    backup = tmp_path / "before-upgrade.db"
    schema.backup_database(engine, backup)
    future_migration()
    assert schema.database_status(engine)["state"] == "outdated"
    with pytest.raises(schema.SchemaError, match="upgrade"):
        schema.require_current(engine)
    schema.upgrade_database(engine)
    assert schema.database_status(engine)["revision"] == "0002_test"
    assert rows(engine) == before
    assert_encryption(engine)
    # Backup is still at the prior revision; no migration has touched it.
    old = create_engine(engine.url.set(database=str(backup)))
    try:
        assert schema.database_status(old)["revision"] == schema.BASELINE
        assert rows(old) == before
        assert_encryption(old)
    finally:
        old.dispose()


def test_failed_ddl_and_data_migration_roll_back_and_backup_can_restore(engine, future_migration, tmp_path):
    legacy_database(engine)
    schema.baseline_database(engine)
    before = rows(engine)
    backup = tmp_path / "backup.db"
    schema.backup_database(engine, backup)
    future_migration(fail=True)
    with pytest.raises(OperationalError, match="table_that_does_not_exist"):
        schema.upgrade_database(engine)
    assert rows(engine) == before
    assert schema.database_status(engine)["revision"] == schema.BASELINE
    with engine.connect() as connection:
        assert "migration_probe" not in inspect(connection).get_table_names()
        assert "migration_note" not in {column["name"] for column in inspect(connection).get_columns("accounts")}
    assert_encryption(engine)
    # Restore to a new file through the same consistent-copy operation.
    saved = create_engine(engine.url.set(database=str(backup)))
    restored_path = tmp_path / "restored.db"
    try:
        schema.backup_database(saved, restored_path)
    finally:
        saved.dispose()
    restored = create_engine(engine.url.set(database=str(restored_path)))
    try:
        assert rows(restored) == before
        assert schema.database_status(restored)["revision"] == schema.BASELINE
        assert_encryption(restored)
    finally:
        restored.dispose()


def test_backup_includes_wal_and_refuses_existing_destination(engine, tmp_path):
    legacy_database(engine)
    with engine.connect() as writer:
        writer.exec_driver_sql("PRAGMA journal_mode=WAL")
        writer.exec_driver_sql("PRAGMA wal_autocheckpoint=0")
        writer.exec_driver_sql("UPDATE accounts SET name='committed in WAL' WHERE id=1")
        writer.commit()
        destination = tmp_path / "wal-backup.db"
        schema.backup_database(engine, destination)
        with pytest.raises(FileExistsError):
            schema.backup_database(engine, destination)
    restored = create_engine(engine.url.set(database=str(destination)))
    try:
        assert rows(restored) == rows(engine)
        assert_encryption(restored)
    finally:
        restored.dispose()


def test_versioned_schema_drift_is_rejected_before_upgrade(engine):
    schema.initialize_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("ALTER TABLE accounts ADD COLUMN drift TEXT")
    with pytest.raises(schema.SchemaError, match="does not match"):
        schema.upgrade_database(engine)
    with pytest.raises(schema.SchemaError, match="does not match"):
        schema.require_current(engine)


def test_invalid_foreign_keys_prevent_baseline(engine):
    legacy_database(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE transactions SET account_id=9999 WHERE id=1")
    with pytest.raises(schema.SchemaError, match="foreign-key"):
        schema.baseline_database(engine)
    with engine.connect() as connection:
        assert "alembic_version" not in inspect(connection).get_table_names()
        assert connection.exec_driver_sql("SELECT account_id FROM transactions WHERE id=1").scalar() == 9999


def test_failed_initialization_rolls_back_all_tables(engine, future_migration):
    future_migration(fail=True)
    with pytest.raises(OperationalError, match="table_that_does_not_exist"):
        schema.initialize_database(engine)
    with engine.connect() as connection:
        assert inspect(connection).get_table_names() == []


def test_reset_recreates_version_and_default_setting(engine):
    legacy_database(engine)
    schema.baseline_database(engine)
    schema.upgrade_database(engine)
    app = create_app(config_for(engine))
    result = app.test_cli_runner().invoke(args=["reset-db", "--yes"])
    assert result.exit_code == 0, result.output
    schema.require_current(engine)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM accounts").scalar() == 0
        assert connection.exec_driver_sql("SELECT value FROM settings WHERE key='base_currency'").scalar() == "TWD"
    with app.app_context():
        db.session.remove()
        db.engine.dispose()


def test_cli_explicit_copy_workflow_and_failure_exit(tmp_path):
    tool = Path(__file__).resolve().parents[1] / "schema_tool.py"
    path = tmp_path / "cli.db"

    def run(*args):
        return subprocess.run(
            [sys.executable, str(tool), "--database", str(path), *args],
            capture_output=True, text=True, timeout=30,
        )

    assert run("status").returncode == 1
    assert not path.exists()
    assert run("init").returncode == 0
    assert "current" in run("status").stdout
    assert run("upgrade").returncode == 0
    backup = tmp_path / "backup.db"
    assert run("backup", str(backup)).returncode == 0
    assert run("backup", str(backup)).returncode == 1
