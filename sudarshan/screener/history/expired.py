"""Upstox's expired contracts as rows, or why an answer cannot be used (M9.25, D9). Pure.

    GET /v2/expired-instruments/expiries?instrument_key=NSE_INDEX|Nifty 50
      -> {"status": "success", "data": ["2024-10-03", ...]}
    GET /v2/expired-instruments/option/contract?instrument_key=..&expiry_date=2025-04-17
      -> {"status": "success", "data": [{"instrument_key": "NSE_FO|47983|17-04-2025",
          "strike_price": 20900, "instrument_type": "PE", "expiry": "2025-04-17", "weekly": true, ...}]}

Their day candles come as every day candle does (days.read). A row that cannot be read refuses the whole
answer: a strike silently left out would make another one the nearest to the money.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market.grain import paise

from .days import Unusable

#: An expired contract's key carries its expiry; what the feed's governor lets through (feed/rest.py).
KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{1,15}\|[0-9]{1,12}\|[0-9]{2}-[0-9]{2}-[0-9]{4}")
KINDS = ("CE", "PE")


class Contracts(NamedTuple):
    """One expiry's options: strike (paise) to its call's and put's key, either None when not listed."""

    legs: dict[int, tuple[str | None, str | None]]
    #: Whether Upstox calls them weekly; None when the answer does not say.
    weekly: bool | None = None

    @property
    def levels(self) -> list[int]:
        return sorted(self.legs)


def _rows(payload: Any) -> list:
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or payload.get("status") != "success":
        raise Unusable("the answer holds no list")
    return rows


def expiries(payload: Any) -> list[date]:
    """The expiries that are over, oldest first."""
    found = set()
    for raw in _rows(payload):
        try:
            found.add(date.fromisoformat(raw))
        except (TypeError, ValueError):
            raise Unusable("an expiry has a date that cannot be read") from None
    return sorted(found)


def contracts(payload: Any, expiry: date) -> Contracts:
    """The calls and puts of ``expiry``."""
    legs: dict[int, list[str | None]] = {}
    said: set[bool | None] = set()
    for row in _rows(payload):
        if not isinstance(row, dict):
            raise Unusable("a contract cannot be read")
        kind, key = row.get("instrument_type"), row.get("instrument_key")
        if kind not in KINDS:
            continue  # a future would be another list; it is no strike here
        level = paise(row.get("strike_price"))
        if not isinstance(key, str) or not KEY_RE.fullmatch(key) or level is None or level <= 0:
            raise Unusable("a contract has no key or no strike")
        if row.get("expiry") not in (None, expiry.isoformat()):
            raise Unusable("a contract is of another expiry")
        legs.setdefault(level, [None, None])[KINDS.index(kind)] = key
        weekly = row.get("weekly")
        said.add(weekly if isinstance(weekly, bool) else None)
    if not legs:
        raise Unusable("the answer holds no option")
    return Contracts(
        {strike: (call, put) for strike, (call, put) in legs.items()},
        said.pop() if len(said) == 1 else None,
    )


__all__ = ["Contracts", "contracts", "expiries"]
