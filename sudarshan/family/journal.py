"""The journal a member is given (M14.9), and one day's report (M16.14): how many trades the owner
closed, how many won and lost, and the share that won. Without money, unless the owner switched the
money on for that member.

Three things decide what is on the phone, and the strictest wins:

* the owner's switch for the member (``journal``: ``restricted`` counts, ``view`` with the money),
  asked of this service's own rows on every request. OpenAlgo applied its own note of it already
  (``publish/journal.py``): money it sent for a member whose switch here says counts is dropped;
* the member's P&L switch: hidden, there is no money, and no won, lost or share either, as the
  day's summary has always done (Y16);
* the member's Orders switch: hidden, the number of trades goes, and with it everything it can be
  worked out from: won, lost and even, each day's count, and the share that won finer than a
  whole percent (``partmask.py`` has the rule, which OpenAlgo's publisher applies first).

A figure that is hidden is null and its category is in ``hidden``: the phone says "Hidden" and
never shows a zero. Read when a screen asks and kept in memory only (``partread.py``): no figure of
the owner's is written to family.db.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from . import fields, partmask, privacy
from .contract import JOURNAL_PERIODS
from .errors import Invalid
from .internal_client import InternalClient
from .listener import Response
from .partread import Pace, PartReader, state_of
from .switches import Switches

KIND, REF, MONEY = "journal", "trades", "view"


def day_of(value: Any) -> int | None:
    """A day as the phone names it (20261216), or None for anything else."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) == 8:
        value = int(value)
    return fields.day(value)


def shown(data: Mapping[str, Any], *, money: bool, hidden: tuple[str, ...]) -> dict[str, Any]:
    """The part's answer as this member may see it: named fields only, then what each category
    they are not shown takes away (``partmask.journal``, the rule OpenAlgo's publisher applied on
    its own note already), and money only where ``money`` (the switch's own level) says so."""
    raw, cash = data.get("totals"), data.get("money")
    totals = None
    if isinstance(raw, dict):
        share = fields.number(raw.get("won_percent"))
        totals = {"trades": fields.counted(raw.get("trades")),
                  **{name: fields.counted(raw.get(name)) for name in partmask.COUNTS},
                  "won_percent": share if share is not None and 0 <= share <= 100 else None}  # fmt: skip
    figures = None
    if isinstance(cash, dict):
        paise = {name: fields.whole(cash.get(name))
                 for name in ("net_paise", "gross_paise", "charges_paise")}  # fmt: skip
        if None not in paise.values():
            missing = cash.get("charges_missing")
            figures = {**paise, "charges_estimated": cash.get("charges_estimated") is not False,
                       "charges_missing": None if missing is None else fields.count(missing)}  # fmt: skip
    days = []
    for row in fields.rows(data.get("days")):
        if (day := day_of(row.get("day"))) is not None:
            days.append({"day": day, "trades": fields.counted(row.get("trades")),
                         "won": fields.counted(row.get("won")),
                         "net_paise": fields.whole(row.get("net_paise"))})  # fmt: skip
    totals, figures, days = partmask.journal(
        totals, figures, days, pnl="pnl" not in hidden, orders="orders" not in hidden,
        amounts=money,
    )  # fmt: skip
    return {"totals": totals, "money": figures, "days": days}


class Journal:
    """The members' journal: one route, used from the service's one event loop."""

    def __init__(self, *, client: InternalClient, switches: Switches, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words="journal_down", clock=clock, pace=pace)
        self.switches = switches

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
        asked = {"period": period} if day is None else {"day": day}
        at, data = await self.reader.read(member, KIND, **asked)
        hidden = privacy.hidden_categories(member.get("privacy"))
        return Response.ok({"state": state_of(data), "period": period, "day": day,
                            **shown(data, money=level == MONEY, hidden=hidden),
                            "hidden": [c for c in ("pnl", "orders") if c in hidden],
                            "at": at})  # fmt: skip

    def forget(self, member_id: int) -> None:
        """The member's switches changed: nothing read before it is shown again."""
        self.reader.forget(member_id)

    def health(self) -> dict[str, int]:
        return {"reads": self.reader.reads}
