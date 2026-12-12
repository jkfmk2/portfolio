"""Shared calendar-date validation for query strings and JSON payloads."""

import re
from datetime import date

from pydantic_core import PydanticCustomError


def parse_date(value) -> date:
    if type(value) is date:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise PydanticCustomError("invalid_date", "日期須為有效的 YYYY-MM-DD 日期")


def query_date(value: str | None, default: date | None = None) -> date | None:
    # Only omission selects a default; an explicitly empty date is invalid.
    return default if value is None else parse_date(value)
