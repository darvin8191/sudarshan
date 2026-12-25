"""The market alerts' one read of the portfolio (M10.2, v0.26.0): the splits and bonuses it keeps.

A price alert set before a split or a bonus stands at another price's level, so sudarshan-alerts
stops it on the ex-date (``alerts/market/splits.py``). ``splits`` answers, under the alerts purpose
alone, each split and bonus the nightly read holds (``corpactions.py``, ``ca_event``) from the last
year to a month ahead: the ISIN, the kind, the ex-date and the ratio as Upstox writes it. Public facts
only: no quantity, tab or decision. From the store alone, never Upstox, and behind
``SUDARSHAN_PORTFOLIO_INSIGHTS`` as the read that fills it is (``kinds.SWITCHED_OPS``).
"""

from __future__ import annotations

from typing import Any

from ..core.corpactions import LOT_KINDS
from ..core.days import add_days, day_of_instant
from ..store import Tx
from . import op
from .common import OWNER, answer, need

#: An alert lives 60 days unless it is told not to end; one kept longer is stopped by the read of
#: its own ex-date. A month ahead: a day the portfolio cannot be asked, the date is known already.
BACK_DAYS, AHEAD_DAYS = 370, 30


def listed(tx: Tx, today: int) -> dict[str, Any]:
    """The events by ex-date, and when any share's list was last read cleanly."""
    events = [
        {"isin": e["isin"], "kind": e["kind"], "ex_day": e["ex_day"],
         "ratio": None if e["ratio_num"] is None else f"{e['ratio_num']}:{e['ratio_den']}"}
        for e in tx.ca_events(from_day=add_days(today, -BACK_DAYS), to_day=add_days(today, AHEAD_DAYS))
        if e["kind"] in LOT_KINDS
    ]  # fmt: skip
    reads = [row["read_at"] for row in tx.ca_reads() if row["state"] in ("ok", "none")]
    return {"as_of": max(filter(None, reads), default=None), "events": events}


@op("splits")
async def splits(ctx, message):
    store, today = need(ctx), day_of_instant(ctx.clock())
    return await answer(lambda: store.read(OWNER, lambda tx: listed(tx, today)))
