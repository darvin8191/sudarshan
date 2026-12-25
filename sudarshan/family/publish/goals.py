"""The goals the owner shares with a member (M7.34): the publisher's side.

Read from the portfolio as the owner's Goals page reads them (``ring.py``, op ``goals_list``). One
switch a goal, so a goal added later is shared with nobody by itself. A goal leaves with its name,
its date, the months left and whether it is on track; how far it is, what it holds now, its target
and what to add each month only for a member whose switch says ``view`` (``partmask.goal``: the
share reached beside the portfolio's value would give the target away). All of it but the name
and the dates goes for a member whose P&L OpenAlgo's note of their privacy says is hidden.

Never: which tabs it counts, the assumed return, whose goal it is, a goal that is archived.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .. import partmask
from ..contract import LIMITS
from ..fields import counted, day, rows, text, whole
from . import Grant, ring

KIND, MONEY = "goal", "view"
NAME = 60
PERCENT = re.compile(r"[0-9]{1,6}(?:\.[0-9]{1,6})?")


def _percent(value: Any) -> float | None:
    """How far a goal is, to one place: the portfolio's own four would tell a day's move."""
    if not isinstance(value, str) or not PERCENT.fullmatch(value):
        return None
    return round(float(value), 1)


def _goal(raw: Mapping[str, Any], money: bool) -> dict[str, Any]:
    known = raw.get("problem") is None
    money = money and known
    return {
        "id": raw["id"], "name": text(raw.get("name"), NAME),
        "name_alt": text(raw.get("name_alt"), NAME) or None,
        "target_day": day(raw.get("target_day")),
        "months_left": counted(raw.get("months_left")) if known else None,
        "percent": _percent(raw.get("progress_pct")) if known else None,
        "on_track": raw.get("on_track") is True if known else None,
        "value_paise": whole(raw.get("value_now_paise")) if money else None,
        "target_paise": whole(raw.get("target_paise")) if money else None,
        "monthly_paise": whole(raw.get("required_monthly_paise")) if money else None,
        "problem": not known, "partial": bool(raw.get("gone_tab_ids")),
    }  # fmt: skip


def answer(fields: Mapping[str, Any], grant: Grant) -> dict[str, Any]:
    """Every goal switched on for the member, in the owner's own order."""
    grant.need(KIND)
    levels = grant.kinds[KIND]
    try:
        found = ring.ask("portfolio", "goals_list")
    except ring.Off:
        return {"state": "off", "goals": []}
    except ring.Down:
        return {"state": "down", "goals": []}
    mine = [g for g in rows(found.get("goals"))
            if type(g.get("id")) is int and str(g["id"]) in levels and g.get("archived") is not True
            and text(g.get("name"), NAME)]  # fmt: skip
    goals = [partmask.goal(_goal(g, levels[str(g["id"])] == MONEY), pnl=grant.shows("pnl"),
                           amounts=levels[str(g["id"])] == MONEY)
             for g in mine[: LIMITS["member_goals"]]]  # fmt: skip
    return {"state": "ok", "goals": goals}
