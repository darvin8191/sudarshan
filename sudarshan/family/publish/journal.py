"""The journal's counts for a member (M14.9), and one day's report (M16.14): the publisher's side.

The journal is asked as the owner's page asks (``ring.py``, op ``analytics``), for a period or for
one day, live trades only. What leaves here is how many trades were closed, how many won, lost or
came out even, and the share that won; and for each day, how many and how many won. The money of
them (net, gross, charges, each day's net) leaves only when the owner's switch for this member says
so (level ``view``); at ``restricted`` it is not in the answer at all.

Never, at any level: a symbol, a price, a quantity, a note, a tag, a playbook, a strategy, a
mistake, an open trade, or the text of the owner's own day report.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date
from typing import Any

from . import Grant, Unreadable, ring

KIND, REF, MONEY = "journal", "trades", "view"
#: The days of a year of trading and a little more.
DAYS = 400
RATE = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,4})?")


def _count(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


def _paise(value: Any) -> int:
    return value if type(value) is int else 0


def _rate(value: Any) -> float | None:
    """The journal's share won, a number as text (66.67); None while nothing is decided."""
    return float(value) if isinstance(value, str) and RATE.fullmatch(value) else None


def _is_day(value: int) -> bool:
    try:
        date(value // 10_000, value // 100 % 100, value % 100)
    except ValueError:
        return False
    return 20_200_101 <= value <= 20_991_231


def _day(raw: Any, money: bool) -> dict[str, Any] | None:
    key = raw.get("key") if isinstance(raw, dict) else None
    if not isinstance(key, str) or not key.isdigit() or not _is_day(int(key)):
        return None
    return {"day": int(key), "trades": _count(raw.get("trips")), "won": _count(raw.get("wins")),
            "net_paise": _paise(raw.get("net_paise")) if money else None}  # fmt: skip


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    money = grant.need(KIND, REF) == MONEY
    period, day = fields.get("period"), fields.get("day")
    if (period is None) == (day is None) or (day is not None and not _is_day(day)):
        raise Unreadable("one of period and day")
    args = {"mode": "live", **({"period": period} if day is None else {"from": day, "to": day})}
    try:
        found = ring.ask("journal", "analytics", args)
    except ring.Off:
        return {"state": "off", "totals": None, "money": None, "days": []}
    except ring.Down:
        return {"state": "down", "totals": None, "money": None, "days": []}
    raw = found.get("metrics") if isinstance(found.get("metrics"), dict) else {}
    calendar = found.get("calendar") if isinstance(found.get("calendar"), dict) else {}
    days = calendar.get("days") if isinstance(calendar.get("days"), list) else []
    return {
        "state": "ok",
        "totals": {"trades": _count(raw.get("trips")), "won": _count(raw.get("wins")),
                   "lost": _count(raw.get("losses")), "flat": _count(raw.get("flats")),
                   "won_percent": _rate(raw.get("win_rate"))},
        "money": {"net_paise": _paise(raw.get("net_paise")),
                  "gross_paise": _paise(raw.get("gross_paise")),
                  "charges_paise": _paise(raw.get("charges_paise")),
                  "charges_estimated": raw.get("charges_estimated") is not False,
                  "charges_missing": _count(raw.get("charges_not_estimated"))} if money else None,
        "days": [d for d in (_day(row, money) for row in days[-DAYS:]) if d is not None],
    }  # fmt: skip
