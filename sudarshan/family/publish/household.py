"""The household's net worth for a member the owner switched it on for (M7.41): the publisher's side.

One figure and its day, from the portfolio's op ``networth_close``: the family's net worth at the last
close that had every part of it. A close, and not the figure of the moment: one that moved with
every tick beside the prices a member sees would tell what is held in the tabs they are not shown.

It leaves with the member's own privacy applied (``partmask.household``): no figure while OpenAlgo's
note says their P&L is hidden, and without the trading account's cash while their funds are.

Never: what the figure is made of, by name or amount, a member's part of it, or an earlier day.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .. import partmask
from ..fields import day, rows, whole
from . import Grant, ring

KIND, REF, CASH = "household", "total", "cash"


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    grant.need(KIND, REF)
    funds = grant.shows("funds")
    nothing = {"day": None, "total_paise": None, "with_cash": funds}
    try:
        found = ring.ask("portfolio", "networth_close")
    except ring.Off:
        return {"state": "off", **nothing}
    except ring.Down:
        return {"state": "down", **nothing}
    cash = [whole(part.get("net_paise")) for part in rows(found.get("parts"))
            if part.get("key") == CASH]  # fmt: skip
    cut = partmask.household(day(found.get("day")), whole(found.get("net_paise")),
                             cash[0] if len(cash) == 1 else None, pnl=grant.shows("pnl"),
                             funds=funds)  # fmt: skip
    return {"state": "ok", **cut}
