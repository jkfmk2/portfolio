"""Create a verified SQLCipher copy without changing the source database."""
from __future__ import annotations

import argparse
import getpass
from pathlib import Path

import sqlcipher3


def verify_encrypted(path: Path, key: str) -> None:
    if not key:
        raise ValueError("Password must not be empty")
    with path.open("rb") as file:
        if file.read(16) == b"SQLite format 3\x00":
            raise ValueError("Database is not encrypted")
    check = sqlcipher3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        check.execute("PRAGMA key = " + "'" + key.replace("'", "''") + "'")
        if check.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Encrypted database integrity check failed")
        if check.execute("PRAGMA cipher_integrity_check").fetchall():
            raise ValueError("Encrypted database authentication check failed")
        check.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        check.close()


def encrypt_copy(source: Path, destination: Path, key: str, source_key: str | None = None) -> None:
    source = source.resolve()
    destination = destination.resolve()
    if not source.is_file():
        raise ValueError("Source database does not exist")
    if source == destination:
        raise ValueError("Source and destination must differ")
    if not key:
        raise ValueError("Password must not be empty")
    if source_key is not None:
        verify_encrypted(source, source_key)

    # Exclusive creation ensures existing data is never overwritten.
    with destination.open("xb"):
        pass
    try:
        connection = sqlcipher3.connect(f"{source.as_uri()}?mode=ro", uri=True)
        try:
            if source_key is not None:
                connection.execute("PRAGMA key = " + "'" + source_key.replace("'", "''") + "'")
            connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
            connection.execute("ATTACH DATABASE ? AS encrypted KEY ?", (str(destination), key))
            connection.execute("SELECT sqlcipher_export('encrypted')")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            connection.execute(f"PRAGMA encrypted.user_version = {int(version)}")
            connection.execute("DETACH DATABASE encrypted")
        finally:
            connection.close()

        verify_encrypted(destination, key)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--activate", action="store_true",
                        help="Require this encrypted database on subsequent app starts")
    args = parser.parse_args()
    marker = Path(__file__).resolve().parent / "data" / "encrypted-db.path"
    if args.activate and marker.exists():
        parser.error("Encryption configuration already exists; use db_tool.py activate to switch")
    key = getpass.getpass("Encryption password: ")
    if key != getpass.getpass("Confirm password: "):
        parser.error("Passwords do not match")
    encrypt_copy(args.source, args.destination, key)
    if args.activate:
        from db_tool import activate
        activate(args.destination, key, marker)
    print(f"Encrypted copy created: {args.destination}")
    print("The original database and its backups remain unencrypted.")


if __name__ == "__main__":
    main()
