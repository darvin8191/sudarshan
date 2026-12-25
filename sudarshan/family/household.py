"""The household's net worth a member is given (M7.41): one figure at the last full close, off until
the owner switches it on for them.

OpenAlgo cut it to this member already (``publish/household.py``, on its own note of the switch and
of their privacy). Here the same rule runs again on this service's own rows (``partmask.household``):
with the member's P&L hidden there is no figure, and one that still has the trading account's cash
in it is dropped while their funds are hidden, never passed on to be subtracted from.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import fields, partmask, privacy
from .internal_client import InternalClient
from .listener import Response
from .partread import Pace, PartReader, state_of
from .switches import Switches

KIND, REF = "household", "total"


class Household:
    """The members' household total: one route, used from the service's one event loop."""

    def __init__(self, *, client: InternalClient, switches: Switches, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words="household_down", clock=clock, pace=pace)
        self.switches = switches

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member = session.member
        await self.switches.need(int(member["id"]), KIND, REF)
        at, data = await self.reader.read(member, "household")
        hidden = privacy.hidden_categories(member.get("privacy"))
        # Only an answer that says the cash is out of it (or a member shown funds) has a figure:
        # nothing here could take the cash out again.
        cut = data.get("with_cash") is False
        total = fields.whole(data.get("total_paise")) if cut or "funds" not in hidden else None
        found = partmask.household(fields.day(data.get("day")), total, 0,
                                   pnl="pnl" not in hidden, funds=True)  # fmt: skip
        return Response.ok({"state": state_of(data), **found, "with_cash": not cut,
                            "hidden": [c for c in ("pnl", "funds") if c in hidden], "at": at})  # fmt: skip

    def forget(self, member_id: int) -> None:
        self.reader.forget(member_id)

    def health(self) -> dict[str, int]:
        return {"reads": self.reader.reads}
