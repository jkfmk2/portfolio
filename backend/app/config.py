import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)
ENCRYPTED_MARKER = DATA_DIR / "encrypted-db.path"
if ENCRYPTED_MARKER.exists() and not ENCRYPTED_MARKER.read_text(encoding="utf-8").strip():
    raise RuntimeError("Encrypted database configuration is empty")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY") or None
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{(DATA_DIR / 'app.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 1024 * 1024
    JSON_SORT_KEYS = False
    JSON_AS_ASCII = False
    BASE_CURRENCY = os.getenv("BASE_CURRENCY", "TWD").upper()

    if encrypted_path := (
        ENCRYPTED_MARKER.read_text(encoding="utf-8").strip()
        if ENCRYPTED_MARKER.exists()
        else os.getenv("PORTFOLIO_ENCRYPTED_DB")
    ):
        key = os.getenv("PORTFOLIO_DB_KEY")
        if not key:
            raise RuntimeError("PORTFOLIO_DB_KEY is required for the encrypted database")
        if not Path(encrypted_path).is_file():
            raise RuntimeError("Encrypted database does not exist; migrate it first")
        SQLALCHEMY_DATABASE_URI = URL.create(
            "sqlite+pysqlcipher", password=key, database=str(Path(encrypted_path).resolve())
        )
