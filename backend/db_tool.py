"""Offline encrypted database management; stop the backend before switching databases."""
from __future__ import annotations

import argparse
import getpass
import os
import tempfile
from pathlib import Path

from encrypt_db import encrypt_copy, verify_encrypted

MARKER = Path(__file__).resolve().parent / "data" / "encrypted-db.path"


def activate(database: Path, key: str, marker: Path = MARKER) -> None:
    database = database.resolve()
    verify_encrypted(database, key)
    # Never replace the working configuration until validation has succeeded.
    descriptor, filename = tempfile.mkstemp(dir=marker.parent, prefix=".encrypted-db-")
    temporary = Path(filename)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(str(database))
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, marker)
    finally:
        temporary.unlink(missing_ok=True)


def status(marker: Path = MARKER) -> str:
    if not marker.exists():
        return "No persistent encrypted database configured; environment settings may still apply."
    value = marker.read_text(encoding="utf-8").strip()
    if not value:
        raise ValueError("Encrypted database configuration is empty")
    path = Path(value)
    if not path.is_file():
        raise ValueError(f"Configured database is missing: {path}")
    with path.open("rb") as file:
        if file.read(16) == b"SQLite format 3\x00":
            raise ValueError("Configured database is plaintext")
    return f"Configured database: {path}\nHeader is not plaintext SQLite. Use verify to check encryption, password and integrity."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    for name in ("activate", "verify"):
        command = commands.add_parser(name)
        command.add_argument("database", type=Path)
    for name in ("encrypt", "backup", "restore"):
        command = commands.add_parser(name)
        command.add_argument("source", type=Path)
        command.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "status":
            print(status())
            return
        if args.command in {"encrypt", "backup", "restore"}:
            if not args.source.is_file():
                parser.error("Source database does not exist")
            if args.destination.exists():
                parser.error("Destination already exists; use a new path")
        key = getpass.getpass("Database password: ")
        if args.command == "encrypt":
            if key != getpass.getpass("Confirm password: "):
                parser.error("Passwords do not match")
            encrypt_copy(args.source, args.destination, key)
        elif args.command in {"backup", "restore"}:
            encrypt_copy(args.source, args.destination, key, source_key=key)
        elif args.command == "activate":
            activate(args.database, key)
        else:
            verify_encrypted(args.database, key)
        print(f"{args.command}: verified successfully")
        if args.command in {"encrypt", "backup", "restore"}:
            print("Source retained. Destination is encrypted; active configuration is unchanged.")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    except Exception:
        parser.exit(1, "Database operation failed; check password, database integrity and file access.\n")


if __name__ == "__main__":
    main()
