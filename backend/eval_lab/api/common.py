from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy.inspection import inspect


def row(obj: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    if obj is None:
        return {}
    out = {}
    for c in inspect(obj).mapper.column_attrs:
        if exclude and c.key in exclude:
            continue
        v = getattr(obj, c.key)
        out[c.key] = v.isoformat() if isinstance(v, datetime) else v
    return out


def not_found(what: str = "Item") -> HTTPException:
    return HTTPException(404, f"{what} not found")


def bad(msg: str) -> HTTPException:
    return HTTPException(400, msg)
