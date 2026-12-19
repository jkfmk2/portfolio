import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlcipher3
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

from app import create_app
from app.extensions import db
from tests.config import TestConfigBase
from encrypt_db import encrypt_copy
from db_tool import activate, status


def test_encrypted_copy_and_sqlalchemy_connection(tmp_path):
    source = tmp_path / "source.db"
    target = tmp_path / "encrypted.db"
    with sqlite3.connect(source) as conn:
        conn.execute("CREATE TABLE sample (value TEXT)")
        conn.execute("INSERT INTO sample VALUES ('sensitive')")

    key = "test ' quote 密碼"
    encrypt_copy(source, target, key)

    with sqlite3.connect(source) as conn:
        assert conn.execute("SELECT value FROM sample").fetchone()[0] == "sensitive"
    with sqlite3.connect(target) as conn:
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("SELECT * FROM sample").fetchall()

    url = URL.create("sqlite+pysqlcipher", password=key, database=str(target))
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            assert conn.execute(text("SELECT value FROM sample")).scalar() == "sensitive"
    finally:
        engine.dispose()

    with sqlcipher3.connect(str(target)) as conn:
        conn.execute("PRAGMA key = 'wrong'")
        with pytest.raises(sqlcipher3.DatabaseError):
            conn.execute("SELECT * FROM sample").fetchall()


def test_existing_destination_is_never_overwritten(tmp_path):
    source = tmp_path / "source.db"
    target = tmp_path / "existing.db"
    sqlite3.connect(source).close()
    target.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        encrypt_copy(source, target, "password")
    assert target.read_bytes() == b"keep"


def test_flask_can_use_encrypted_database(tmp_path):
    source = tmp_path / "app.db"
    target = tmp_path / "encrypted.db"

    class PlainConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{source.as_posix()}"

    create_app(PlainConfig, initialize=True)
    encrypt_copy(source, target, "strong test password")

    class EncryptedConfig(TestConfigBase):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = URL.create(
            "sqlite+pysqlcipher", password="strong test password", database=str(target)
        )

    app = create_app(EncryptedConfig)
    with app.app_context():
        assert isinstance(db.engine.pool, NullPool)
    response = app.test_client().get("/api/accounts")
    assert response.status_code == 200
    assert response.get_json() == []

    def list_entities(index):
        path = "/api/instruments" if index % 2 else "/api/prices"
        with app.test_client() as client:
            return client.get(path).status_code

    with ThreadPoolExecutor(max_workers=8) as executor:
        assert list(executor.map(list_entities, range(16))) == [200] * 16


def test_encrypted_backup_restore_and_activation(tmp_path):
    source = tmp_path / "original.db"
    encrypted = tmp_path / "encrypted.db"
    backup = tmp_path / "backup.db"
    restored = tmp_path / "restored.db"
    marker = tmp_path / "encrypted-db.path"
    key = "backup ' 密碼"
    with sqlite3.connect(source) as conn:
        conn.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO sample VALUES (1, 'preserved')")
        conn.execute("PRAGMA user_version = 3")
    encrypt_copy(source, encrypted, key)
    encrypt_copy(encrypted, backup, key, source_key=key)
    encrypt_copy(backup, restored, key, source_key=key)
    with sqlcipher3.connect(str(restored)) as conn:
        conn.execute("PRAGMA key = '" + key.replace("'", "''") + "'")
        assert conn.execute("SELECT * FROM sample").fetchall() == [(1, "preserved")]
        assert conn.execute("PRAGMA user_version").fetchone() == (3,)
    activate(encrypted, key, marker)
    activate(restored, key, marker)
    assert marker.read_text(encoding="utf-8") == str(restored.resolve())
    assert str(restored) in status(marker)
    with pytest.raises(sqlcipher3.DatabaseError):
        activate(encrypted, "wrong", marker)
    assert marker.read_text(encoding="utf-8") == str(restored.resolve())
    with pytest.raises(ValueError):
        activate(source, key, marker)
    assert source.exists() and encrypted.exists() and backup.exists()


def test_failed_backup_does_not_create_destination(tmp_path):
    plain = tmp_path / "plain.db"
    encrypted = tmp_path / "encrypted.db"
    target = tmp_path / "backup.db"
    with sqlite3.connect(plain) as conn:
        conn.execute("CREATE TABLE sample (value TEXT)")
    encrypt_copy(plain, encrypted, "correct")
    with pytest.raises(sqlcipher3.DatabaseError):
        encrypt_copy(encrypted, target, "wrong", source_key="wrong")
    assert not target.exists()


def test_backup_includes_committed_wal_data(tmp_path):
    plain = tmp_path / "plain.db"
    encrypted = tmp_path / "encrypted.db"
    backup = tmp_path / "backup.db"
    with sqlite3.connect(plain) as conn:
        conn.execute("CREATE TABLE sample (value TEXT)")
    encrypt_copy(plain, encrypted, "password")
    writer = sqlcipher3.connect(str(encrypted))
    try:
        writer.execute("PRAGMA key = 'password'")
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("INSERT INTO sample VALUES ('committed WAL data')")
        writer.commit()
        encrypt_copy(encrypted, backup, "password", source_key="password")
        with sqlcipher3.connect(str(backup)) as reader:
            reader.execute("PRAGMA key = 'password'")
            assert reader.execute("SELECT value FROM sample").fetchall() == [("committed WAL data",)]
    finally:
        writer.close()
