"""Checked, transactional Alembic operations for SQLite and SQLCipher."""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"
BASELINE = "0001_baseline"


class SchemaError(RuntimeError):
    """A database cannot safely be used or migrated by this application."""


def migration_config(connection=None) -> AlembicConfig:
    config = AlembicConfig()
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    config.attributes["connection"] = connection
    return config


def head_revision() -> str:
    return ScriptDirectory.from_config(migration_config()).get_current_head()


def _canonical(value):
    return json.dumps(value, sort_keys=True, default=str)


def schema_signature(connection) -> dict:
    """Compare structure, not data; do not accept extra tables, views or triggers."""
    inspector = inspect(connection)
    signature = {}
    for table in sorted(set(inspector.get_table_names()) - {"alembic_version"}):
        columns = [
            {
                "name": column["name"],
                "type": str(column["type"]).upper(),
                "nullable": column["nullable"],
                "default": column["default"],
                "computed": column.get("computed"),
            }
            for column in inspector.get_columns(table)
        ]
        sql = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).scalar() or ""
        signature[table] = _canonical({
            "columns": sorted(columns, key=lambda item: item["name"]),
            "pk": inspector.get_pk_constraint(table),
            "foreign_keys": sorted(map(_canonical, inspector.get_foreign_keys(table))),
            "unique": sorted(map(_canonical, inspector.get_unique_constraints(table))),
            "indexes": sorted(map(_canonical, inspector.get_indexes(table))),
            # Reflection can omit expression indexes; include their definitions.
            "index_sql": sorted(connection.exec_driver_sql(
                "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",
                (table,),
            ).all()),
            "checks": sorted(map(_canonical, inspector.get_check_constraints(table))),
            "options": [
                bool(re.search(pattern, sql, re.I))
                for pattern in (r"\bAUTOINCREMENT\b", r"\bWITHOUT\s+ROWID\b", r"\bSTRICT\s*$")
            ],
        })
    for kind, name, sql in connection.exec_driver_sql(
        "SELECT type, name, sql FROM sqlite_master WHERE type IN ('view', 'trigger') ORDER BY name"
    ):
        signature[f"{kind}:{name}"] = sql
    return signature


@contextmanager
def _write_transaction(engine):
    # Python's SQLite legacy transaction mode does not BEGIN for DDL. Explicitly
    # begin so table rebuilds, data changes and the version row roll back together.
    if engine.dialect.name != "sqlite":
        raise SchemaError("Only SQLite / SQLCipher databases are supported.")
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        try:
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise


@lru_cache(maxsize=32)
def _expected_schema(revision: str) -> dict:
    engine = create_engine("sqlite:///:memory:")
    try:
        with _write_transaction(engine) as connection:
            command.upgrade(migration_config(connection), revision)
            return schema_signature(connection)
    finally:
        engine.dispose()


def _assert_schema(connection, revision: str) -> None:
    actual = schema_signature(connection)
    expected = _expected_schema(revision)
    mismatches = sorted(name for name in actual.keys() | expected.keys()
                        if actual.get(name) != expected.get(name))
    if mismatches:
        raise SchemaError(
            "Schema does not match revision " + revision + ": " + ", ".join(mismatches)
            + ". No baseline/upgrade was applied. Use a verified backup or a reviewed migration."
        )


def _revision(connection) -> str | None:
    inspector = inspect(connection)
    if "alembic_version" not in inspector.get_table_names():
        return None
    columns = inspector.get_columns("alembic_version")
    if (len(columns) != 1 or columns[0]["name"] != "version_num"
            or str(columns[0]["type"]).upper() != "VARCHAR(32)"
            or columns[0]["nullable"]
            or columns[0]["default"] is not None
            or inspector.get_check_constraints("alembic_version")
            or inspector.get_foreign_keys("alembic_version")
            or inspector.get_indexes("alembic_version")
            or inspector.get_unique_constraints("alembic_version")
            or inspector.get_pk_constraint("alembic_version")["constrained_columns"] != ["version_num"]):
        raise SchemaError("Invalid alembic_version table; restore or investigate before upgrading.")
    rows = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalars().all()
    known = {item.revision for item in ScriptDirectory.from_config(migration_config()).walk_revisions()}
    if len(rows) != 1 or rows[0] not in known:
        raise SchemaError("Unknown or invalid database revision. Use matching application code.")
    return rows[0]


def _status(connection) -> dict:
    revision = _revision(connection)
    head = head_revision()
    if revision is None:
        if not schema_signature(connection):
            return {"state": "empty", "revision": None, "head": head}
        _assert_schema(connection, BASELINE)
        return {"state": "legacy", "revision": None, "head": head}
    _assert_schema(connection, revision)
    return {"state": "current" if revision == head else "outdated", "revision": revision, "head": head}


def database_status(engine) -> dict:
    if engine.dialect.name != "sqlite":
        raise SchemaError("Only SQLite / SQLCipher databases are supported.")
    with engine.connect() as connection:
        return _status(connection)


def require_current(engine) -> None:
    path = engine.url.database
    if path and path != ":memory:" and not Path(path).is_file():
        raise SchemaError("Database is missing. Run `python schema_tool.py init` before starting.")
    state = database_status(engine)
    if state["state"] != "current":
        action = {"empty": "init", "legacy": "baseline", "outdated": "upgrade"}[state["state"]]
        raise SchemaError(
            f"Database schema is {state['state']}. Stop the backend, back up the database, "
            f"then run `python schema_tool.py {action}` from backend/."
        )


def _check_integrity(connection) -> None:
    if connection.exec_driver_sql("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise SchemaError("Database integrity check failed.")
    if connection.exec_driver_sql("PRAGMA foreign_key_check").fetchone() is not None:
        raise SchemaError("Database contains invalid foreign-key references.")
    if connection.dialect.driver == "pysqlcipher":
        if connection.exec_driver_sql("PRAGMA cipher_integrity_check").fetchall():
            raise SchemaError("Encrypted database authentication check failed.")


def initialize_database(engine, base_currency: str = "TWD") -> None:
    """Initialize a truly empty database; never stamp or repair existing tables."""
    with _write_transaction(engine) as connection:
        state = _status(connection)
        if state["state"] == "current":
            return
        if state["state"] != "empty":
            raise SchemaError("Database is not empty. Back up, then use baseline or upgrade.")
        command.upgrade(migration_config(connection), "head")
        connection.exec_driver_sql(
            "INSERT INTO settings (key, value) VALUES (?, ?)", ("base_currency", base_currency)
        )
        _assert_schema(connection, head_revision())
        _check_integrity(connection)


def baseline_database(engine) -> None:
    """Stamp only the exact frozen pre-migration schema, without rewriting rows."""
    with _write_transaction(engine) as connection:
        state = _status(connection)
        if state["revision"] == BASELINE:
            return
        if state["state"] != "legacy":
            raise SchemaError("Baseline is only for a verified, unversioned legacy database.")
        _check_integrity(connection)
        command.stamp(migration_config(connection), BASELINE)


def upgrade_database(engine) -> None:
    with _write_transaction(engine) as connection:
        state = _status(connection)
        if state["state"] not in {"current", "outdated"}:
            raise SchemaError("Run init for an empty database, or baseline for a verified legacy database.")
        _check_integrity(connection)
        command.upgrade(migration_config(connection), "head")
        _assert_schema(connection, head_revision())
        _check_integrity(connection)


def backup_database(engine, destination: Path) -> None:
    """Create a new consistent backup including committed WAL; never overwrite."""
    source = Path(engine.url.database).resolve()
    destination = destination.resolve()
    if not source.is_file() or source == destination:
        raise SchemaError("Backup requires an existing database and a different destination.")
    if engine.dialect.driver == "pysqlcipher":
        from encrypt_db import encrypt_copy

        key = engine.url.password
        encrypt_copy(source, destination, key, source_key=key)
        return
    if engine.dialect.driver != "pysqlite":
        raise SchemaError("Unsupported database driver for backup.")
    with destination.open("xb"):
        pass
    try:
        source_connection = engine.raw_connection()
        try:
            target = sqlite3.connect(destination)
            try:
                source_connection.driver_connection.backup(target)
                if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise SchemaError("Backup integrity check failed.")
            finally:
                target.close()
        finally:
            source_connection.close()
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
