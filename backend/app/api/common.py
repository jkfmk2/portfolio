from __future__ import annotations

from flask import jsonify, request
from functools import wraps
from pydantic import BaseModel, ValidationError
from sqlalchemy import text

from ..extensions import db

MAX_RANGE_DAYS = 100 * 366


def serialized_write(view):
    """Hold SQLite's write reservation across validation and commit."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        try:
            connection = db.session.connection()
            if not connection.connection.driver_connection.in_transaction:
                db.session.execute(text("BEGIN IMMEDIATE"))
            return view(*args, **kwargs)
        finally:
            # Includes validation failures and idempotent responses. Release the
            # reservation even when an embedding caller retains the app context.
            db.session.rollback()
    return wrapped


def range_too_large(start, end) -> bool:
    return (end - start).days > MAX_RANGE_DAYS or end.year == 9999 or start.year == 1


def error(message: str, status: int = 400, details=None):
    payload = {"error": message}
    if details is not None:
        payload["details"] = details
    return jsonify(payload), status


def get_json() -> dict:
    return request.get_json(silent=True) or {}


def parse(model: type[BaseModel], data):
    try:
        return model.model_validate(data or {}), None
    except ValidationError as exc:
        details = exc.errors(include_url=False, include_context=False)
        return None, error(
            "invalid_date" if any(item["type"] == "invalid_date" for item in details)
            else "validation_error",
            400,
            details,
        )


def apply_fields(obj, payload: dict) -> None:
    for key, value in payload.items():
        setattr(obj, key, value)
