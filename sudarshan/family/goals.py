"""The goals the owner shares with a member (M7.34): one switch a goal, off until he turns it on.

How far a goal is moves with the portfolio, so all of that (the share reached, whether it is on
track, the amounts) goes while the member's P&L is hidden; the name, the date and the months left
stay. The amounts are there only for a goal whose switch for this member says ``view``, and how
far it has come only with them: beside the portfolio's value, which the member may be shown, the
share reached would give the target away. OpenAlgo left all of that out already
(``publish/goals.py``, on its own note of the switch and of the member's privacy), and what it
sent by mistake is dropped here by the same rule (``partmask.goal``), as is a goal this service
has no switch of its own for.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from . import fields, partmask, privacy
from .contract import LIMITS
from .internal_client import InternalClient
from .listener import Response
from .partread import Pace, PartReader, state_of
from .switches import Switches

KIND, MONEY = "goal", "view"
NAME = 60


def goal_of(raw: Mapping[str, Any], levels: Mapping[str, str], pnl: bool) -> dict[str, Any] | None:
    """A goal as this member may see it: named fields only, then ``partmask.goal`` on this
    service's own switch and the member's own row; None when it is not theirs."""
    ident, name = raw.get("id"), fields.text(raw.get("name"), NAME)
    level = levels.get(str(ident)) if type(ident) is int else None
    if level is None or not name:
        return None
    percent = fields.number(raw.get("percent"))
    found = {"id": ident, "name": name, "name_alt": fields.text(raw.get("name_alt"), NAME) or None,
             "target_day": fields.day(raw.get("target_day")),
             "months_left": fields.counted(raw.get("months_left")),
             "percent": percent if percent is not None and percent >= 0 else None,
             "on_track": raw.get("on_track") is True,
             **{n: fields.whole(raw.get(n)) for n in partmask.AMOUNTS},
             "problem": raw.get("problem") is True, "partial": raw.get("partial") is True}  # fmt: skip
    return partmask.goal(found, pnl=pnl, amounts=level == MONEY)


class Goals:
    """The members' goals: one route, used from the service's one event loop."""

    def __init__(self, *, client: InternalClient, switches: Switches, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words="goals_down", clock=clock, pace=pace)
        self.switches = switches

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member = session.member
        await self.switches.need(int(member["id"]), KIND)
        levels = self.switches.kept(int(member["id"])).get(KIND, {})
        at, data = await self.reader.read(member, "goals")
        hidden = privacy.hidden_categories(member.get("privacy"))
        found = [
            goal_of(raw, levels, "pnl" not in hidden) for raw in fields.rows(data.get("goals"))
        ]
        goals = [g for g in found if g is not None][: LIMITS["member_goals"]]
        return Response.ok({"state": state_of(data), "goals": goals,
                            "hidden": [c for c in ("pnl",) if c in hidden], "at": at})  # fmt: skip

    def forget(self, member_id: int) -> None:
        self.reader.forget(member_id)

    def health(self) -> dict[str, int]:
        return {"reads": self.reader.reads}
