"""TRINETRA's reading of the market for a member (M13.7): one line on their Dashboard, off until the
owner switches it on for them, and only while the TRINETRA view is on.

OpenAlgo reads it and cuts it down (``publish/regime.py``); this service has no key to TRINETRA's
service and passes on named fields only: no score, no level, no reason, and of TRINETRA's own
short label only one made of the known words of a reading (``partmask.label``). The line says
when it was read, and once TRINETRA has stopped publishing it says that too, so an old reading is
never taken for the market now.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from . import fields, partmask
from .contract import REGIME_BIASES, REGIME_FRESH, REGIME_QUALITIES
from .internal_client import InternalClient
from .listener import Response
from .partread import Pace, PartReader, state_of
from .switches import Switches

KIND, REF = "regime", "market"
INSTRUMENTS = ("NIFTY", "BANKNIFTY")
ROWS = 2


def row_of(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    name = fields.text(raw.get("instrument"), 20)
    if raw.get("bias") not in REGIME_BIASES or raw.get("quality") not in REGIME_QUALITIES:
        return None
    if name not in INSTRUMENTS:
        return None
    # The label is free text at its source: only the known words of a reading are passed on.
    return {"instrument": name, "label": partmask.label(raw.get("label")), "bias": raw["bias"],
            "quality": raw["quality"],
            "since": fields.whole(raw.get("since")), "as_of": fields.whole(raw.get("as_of"))}  # fmt: skip


class Regimes:
    """One route, used from the service's one event loop."""

    def __init__(self, *, client: InternalClient, switches: Switches, clock: Callable[[], int],
                 pace: Pace | None = None):  # fmt: skip
        self.reader = PartReader(client, words="regime_down", clock=clock, pace=pace)
        self.switches = switches

    async def route(self, request: Any, args: dict[str, Any], session: Any) -> Response:
        member = session.member
        await self.switches.need(int(member["id"]), KIND, REF)
        _, data = await self.reader.read(member, KIND)
        fresh = data.get("fresh") if data.get("fresh") in REGIME_FRESH else "never"
        found = [row_of(raw) for raw in fields.rows(data.get("rows"))][:ROWS]
        return Response.ok({"state": state_of(data), "fresh": fresh,
                            "read_at": fields.whole(data.get("read_at")),
                            "rows": [r for r in found if r is not None]})  # fmt: skip

    def forget(self, member_id: int) -> None:
        self.reader.forget(member_id)

    def health(self) -> dict[str, int]:
        return {"reads": self.reader.reads}
