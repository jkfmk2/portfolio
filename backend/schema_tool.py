"""Offline schema management. Stop the backend and back up before baseline/upgrade."""
from __future__ import annotations

import argparse
import getpass
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from app.schema import (
    SchemaError, backup_database, baseline_database, database_status,
    initialize_database, upgrade_database,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, help="Explicit database file (for copy/restore drills)")
    parser.add_argument("--encrypted", action="store_true", help="Explicit file uses SQLCipher; prompt for password")
    parser.add_argument("--base-currency", help="Base currency for init (default: app setting or TWD)")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "init", "baseline", "upgrade"):
        commands.add_parser(name)
    commands.add_parser("backup").add_argument("destination", type=Path)
    args = parser.parse_args()
    engine = None
    try:
        if args.encrypted and args.database is None:
            raise SchemaError("--encrypted requires --database; otherwise use the app's encryption settings.")
        if args.database is not None:
            path = args.database.resolve()
            if args.command != "init" and not path.is_file():
                raise SchemaError("Database does not exist.")
            key = getpass.getpass("Database password: ") if args.encrypted else None
            if args.encrypted and not key:
                raise SchemaError("Password must not be empty.")
            url = URL.create("sqlite+pysqlcipher" if args.encrypted else "sqlite", password=key,
                             database=str(path))
            base_currency = "TWD"
        else:
            from app.config import Config

            url = Config.SQLALCHEMY_DATABASE_URI
            base_currency = Config.BASE_CURRENCY
        engine = create_engine(url, echo=False, hide_parameters=True)
        if args.command != "init" and not Path(engine.url.database).is_file():
            raise SchemaError("Database does not exist. Run init for a new database.")
        if args.command == "status":
            state = database_status(engine)
            print(f"State: {state['state']}; revision: {state['revision'] or '(none)'}; head: {state['head']}")
        elif args.command == "init":
            initialize_database(engine, (args.base_currency or base_currency).upper())
            print("Database initialized at head.")
        elif args.command == "baseline":
            baseline_database(engine)
            print("Verified legacy schema marked at baseline. Run upgrade next.")
        elif args.command == "upgrade":
            upgrade_database(engine)
            print("Database upgraded and verified at head.")
        else:
            backup_database(engine, args.destination)
            print("Verified backup created; source and active configuration retained.")
    except (SchemaError, FileExistsError) as exc:
        parser.exit(1, f"{exc}\n")
    except Exception:
        # Never print engine URLs, SQL parameters or passwords in CLI tracebacks.
        parser.exit(1, "Database operation failed; check password, integrity and file access. Any migration transaction was rolled back.\n")
    finally:
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
