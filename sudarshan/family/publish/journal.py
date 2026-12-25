"""The journal's counts for a member (M14.9), and one day's report (M16.14): the publisher's side.

The journal is asked as the owner's page asks (``ring.py``, op ``analytics``), for a period or for
one day, live trades only. What leaves here is how many trades were closed, how many won, lost or
came out even, and the share that won; and for each day, how many and how many won. The money of
them (net, gross, charges, each day's net) leaves only when the owner's switch for this member says
so (level ``view``); at ``restricted`` it is not in the answer at all. The member's own P&L and
Orders choices, as OpenAlgo's note of their privacy has them, take away the rest
(``partmask.journal``): with P&L hidden no won, lost or share, with Orders hidden nothing the
number of trades can be worked out from.

Never, at any level: a symbol, a price, a quantity, a note, a tag, a playbook, a strategy, a
mistake, an open trade, or the text of the owner's own day report.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .. import partmask
from ..fields import count, day, rows, whole
from . import Grant, Unreadable, ring

KIND, REF, MONEY = "journal", "trades", "view"
#: The days of a year of trading and a little more.
DAYS = 400
RATE = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,4})?")


def _rate(value: Any) -> float | None:
    """The journal's share won, a number as text (66.67); None while nothing is decided."""
    return float(value) if isinstance(value, str) and RATE.fullmatch(value) else None


def _day(raw: Mapping[str, Any], money: bool) -> dict[str, Any] | None:
    key = raw.get("key")
    closed = day(int(key)) if isinstance(key, str) and re.fullmatch(r"[0-9]{8}", key) else None
    if closed is None:
        return None
    return {"day": closed, "trades": count(raw.get("trips")), "won": count(raw.get("wins")),
            "net_paise": whole(raw.get("net_paise")) if money else None}  # fmt: skip


def _money(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """The money of the same trades; nothing at all where one of its figures is missing."""
    paise = {name: whole(raw.get(name)) for name in ("net_paise", "gross_paise", "charges_paise")}
    if None in paise.values():
        return None
    return {**paise, "charges_estimated": raw.get("charges_estimated") is not False,
            "charges_missing": count(raw.get("charges_not_estimated"))}  # fmt: skip


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    money = grant.need(KIND, REF) == MONEY
    period, asked = fields.get("period"), fields.get("day")
    if (period is None) == (asked is None) or (asked is not None and day(asked) is None):
        raise Unreadable("one of period and day")
    span = {"period": period} if asked is None else {"from": asked, "to": asked}
    try:
        found = ring.ask("journal", "analytics", {"mode": "live", **span})
    except ring.Off:
        return {"state": "off", "totals": None, "money": None, "days": []}
    except ring.Down:
        return {"state": "down", "totals": None, "money": None, "days": []}
    raw = found.get("metrics") if isinstance(found.get("metrics"), dict) else {}
    calendar = found.get("calendar") if isinstance(found.get("calendar"), dict) else {}
    days = (_day(row, money) for row in rows(calendar.get("days"))[-DAYS:])
    totals = {"trades": count(raw.get("trips")), "won": count(raw.get("wins")),
              "lost": count(raw.get("losses")), "flat": count(raw.get("flats")),
              "won_percent": _rate(raw.get("win_rate"))}  # fmt: skip
    # The member's own P&L and Orders choices, as OpenAlgo's note has them: before the seal.
    totals, cash, listed = partmask.journal(
        totals, _money(raw) if money else None, [d for d in days if d is not None],
        pnl=grant.shows("pnl"), orders=grant.shows("orders"), amounts=money,
    )  # fmt: skip
    return {"state": "ok", "totals": totals, "money": cash, "days": listed}
