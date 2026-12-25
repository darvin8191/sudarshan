"""One field of an answer that came from somewhere else (v0.26.0). Both halves of a part (OpenAlgo's
``publish/`` and the service's own module) build what they pass on field by field with these: a value
of another type than the contract names is nothing, and is never passed through. No I/O.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any


def text(value: Any, most: int) -> str:
    return value.strip()[:most] if isinstance(value, str) else ""


def whole(value: Any) -> int | None:
    return value if type(value) is int else None


def counted(value: Any) -> int | None:
    """A count, or None for what is not one."""
    return value if type(value) is int and value >= 0 else None


def count(value: Any) -> int:
    return counted(value) or 0


def number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value)


def rows(value: Any) -> list[dict[str, Any]]:
    """The records of a list, whatever else stands in it."""
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def day(value: Any) -> int | None:
    """A date as the ring writes one (20261116), or None for anything else."""
    if type(value) is not int or not 20_000_101 <= value <= 20_991_231:
        return None
    try:
        date(value // 10_000, value // 100 % 100, value % 100)
    except ValueError:
        return None
    return value
