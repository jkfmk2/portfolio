import sqlite3

import pytest
import sqlcipher3
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from app import create_app
from app.config import Config
from encrypt_db import encrypt_copy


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

    class PlainConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{source.as_posix()}"

    create_app(PlainConfig)
    encrypt_copy(source, target, "strong test password")

    class EncryptedConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = URL.create(
            "sqlite+pysqlcipher", password="strong test password", database=str(target)
        )

    app = create_app(EncryptedConfig)
    response = app.test_client().get("/api/accounts")
    assert response.status_code == 200
    assert response.get_json() == []
