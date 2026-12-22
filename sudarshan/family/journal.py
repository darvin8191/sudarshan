"""The journal a member is given (M14.9), and one day's report (M16.14): how many trades the owner
closed, how many won and lost, and the share that won. Without money, unless the owner switched the
money on for that member.

Three things decide what is on the phone, and the strictest wins:

* the owner's switch for the member (``journal``: ``restricted`` counts, ``view`` with the money),
  asked of this service's own rows on every request. OpenAlgo applied its own note of it already
  (``publish/journal.py``): money it sent for a member whose switch here says counts is dropped;
* the member's P&L switch: hidden, there is no money, and no won, lost or share either, as the
  day's summary has always done (Y16);
* the member's Orders switch: hidden, the number of trades goes too.

A figure that is hidden is null and its category is in ``hidden``: the phone says "Hidden" and
never shows a zero. Read when a screen asks and kept ``KEEP_MS`` in memory only (Y44): no figure of
the owner's is written to family.db.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from . import privacy
from .contract import JOURNAL_PERIODS, RING_STATES
from .errors import FamilyError, Invalid
from .internal_client import InternalClient
from .listener import Response
from .portfolio_client import Refusal
from .switches import Switches

KIND, REF, MONEY = "journal", "trades", "view"
KEEP_MS = 20_000
COUNTS = ("won", "lost", "flat")


def _count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _paise(value: Any) -> int | None:
    return value if type(value) is int else None


def _percent(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return float(value) if 0 <= value <= 100 else None


def day_of(value: Any) -> int | None:
    """A day as the phone names it (20261216), or None for anything else."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) == 8:
        value = int(value)
    if type(value) is not int:
        return None
    try:
        date(value // 10_000, value // 100 % 100, value % 100)
    except ValueError:
        return None
    return value


def shown(data: Mapping[str, Any], *, money: bool, hidden: tuple[str, ...]) -> dict[str, Any]:
    """The part's answer as this member may see it: named fields only, each category they are not
    shown taken out, and money only where ``money`` (the switch's own level) says so."""
    pnl, orders = "pnl" not in hidden, "orders" not in hidden
    money = money and pnl
    raw, cash = data.get("totals"), data.get("money")
    totals = None
    if isinstance(raw, dict):
        totals = {"trades": _count(raw.get("trades")) if orders else None,
                  **{name: _count(raw.get(name)) if pnl else None for name in COUNTS},
                  "won_percent": _percent(raw.get("won_percent")) if pnl else None}  # fmt: skip
    figures = None
    if money and isinstance(cash, dict):
        paise = {name: _paise(cash.get(name))
                 for name in ("net_paise", "gross_paise", "charges_paise")}  # fmt: skip
        if None not in paise.values():
            figures = {**paise, "charges_estimated": cash.get("charges_estimated") is not False,
                       "charges_missing": _count(cash.get("charges_missing")) or 0}  # fmt: skip
    days = []
    for row in data.get("days") or () if orders or pnl else ():
        day = day_of(row.get("day")) if isinstance(row, dict) else None
        if day is not None:
            days.append({"day": day, "trades": _count(row.get("trades")) if orders else None,
                         "won": _count(row.get("won")) if pnl else None,
                         "net_paise": _paise(row.get("net_paise")) if money else None})  # fmt: skip
    return {"totals": totals, "money": figures, "days": days}


class Journal:
    """The members' journal: one route, used from the service's one event loop."""

    def __init__(self, *, client: InternalClient, switches: Switches, clock: Callable[[], int]):
        self.client, self.switches, self.clock = client, switches, clock
        self.counts = {"reads": 0}
        self._kept: dict[tuple[int, str | int], tuple[int, dict[str, Any]]] = {}

    async def _read(self, member: Mapping[str, Any], what: dict[str, Any]) -> tuple[int, dict]:
        which, now = (int(member["id"]), next(iter(what.values()))), self.clock()
        kept = self._kept.get(which)
        if kept is not None and 0 <= now - kept[0] < KEEP_MS:
            return kept
        try:
            data = await self.client.part(KIND, member, **what)
        except Refusal as exc:
            if exc.state == "not_shared":
                raise FamilyError("not_shared") from None
            raise FamilyError("busy", "journal_down") from None
        self.counts["reads"] += 1
        self._kept[which] = (now, data)
        for old in [k for k, (at, _) in self._kept.items() if now - at >= KEEP_MS]:
            del self._kept[old]
        return self._kept[which]

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member = session.member
        level = await self.switches.need(int(member["id"]), KIND, REF)
        period, day = args.get("period") or None, args.get("day") or None
        if day is not None and (day := day_of(day)) is None:
            raise Invalid(field="day")
        if day is None and period is None:
            period = "month"
        if (day is None) == (period is None) or (period or "month") not in JOURNAL_PERIODS:
            raise Invalid(field="period")
        at, data = await self._read(member, {"period": period} if day is None else {"day": day})
        hidden = privacy.hidden_categories(member.get("privacy"))
        state = data.get("state") if data.get("state") in RING_STATES else "down"
        return Response.ok({"state": state, "period": period, "day": day,
                            **shown(data, money=level == MONEY, hidden=hidden),
                            "hidden": [c for c in ("pnl", "orders") if c in hidden],
                            "at": at})  # fmt: skip

    def forget(self, member_id: int) -> None:
        """The member's switches changed: nothing read before it is shown again."""
        for which in [w for w in self._kept if w[0] == member_id]:
            del self._kept[which]

    def health(self) -> dict[str, int]:
        return dict(self.counts)
