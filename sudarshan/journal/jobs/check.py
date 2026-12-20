"""The close check after the cash post-close session (JB5; cross-design Y22.2).

At the post-close session's end plus 5 minutes (16:05 on a normal day) the day's whole list of
trades is read through the portfolio's journal purpose: a fill the live reads missed is added, a
recorded one Upstox's list no longer holds is marked withdrawn, the day is paired again (the
capture's hooks) and the day is marked checked, with what the check found in the owner's words.
Every open trade whose contract can no longer trade (its expiry day passed, or an NSE or BSE
derivative expiring today) is then marked ended at expiry (``book.expire_open``, review B1).
The sandbox's fills are read from sandbox.db at the same time. A read that does not happen fails
the run, which is asked again every 15 minutes until midnight; the 22:00 read follows whatever
this one did. The day's charges estimate is worked out again from the corrected fills in the same
write as the check's note (v0.24.0 review M4), so the day report's net after estimated charges
counts a fill the check found; so are the day's trade counts (won, lost, flat) from the trades the
check paired again, and, when Upstox's positions were not read at the close, the realised figure
the close took from the journal's own trades. Before, the close's counts of 15:45 stayed: the day
report the check rewrote said "No trades today" beside a trade its fills had just closed, and
counted other trades than its "By strategy" line.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ..capture import Outcome, capture_for
from ..core.words import plural
from ..schedule import JobFailed, register_job
from ..store import Scope
from .day import day_charges, realised_from_trips, trade_counts

OWNER = Scope.owner()


def check_note(out: Outcome) -> str:
    """What the close check found, as the day report and the journal page say it."""
    if not (out.new or out.back or out.withdrawn or out.fixed):
        return "The close check agreed with the fills recorded live."
    parts = []
    if out.new or out.back:
        parts.append(f"found {plural(out.new + out.back, 'more fill', 'more fills')}")
    if out.withdrawn:
        parts.append(f"took out {plural(out.withdrawn, 'fill')} Upstox's book no longer lists")
    if out.fixed:
        parts.append(f"corrected {plural(out.fixed, 'fill')}")
    return f"The close check {', '.join(parts)}; the journal is corrected."


async def check_day(service: Any, today: int, now: int, late: bool) -> str:
    capture = capture_for(service)
    live = await capture.read_live("close_reconcile", withdraw=True)
    if live.state != "ok":
        raise JobFailed(f"The day's trades could not be read for the close check: {live.words}")
    sandbox = await capture.read_sandbox("sandbox_book")
    from ..book import expire_open

    expired = await expire_open(service, now)
    note = check_note(live)

    def write(tx):
        fills = [f for f in tx.fills_of("live", day=today) if f["source"] != "withdrawn"]
        refs = tx.order_refs("live", {f["order_id"] for f in fills})
        charges = day_charges(fills, refs, tx.settings()["charges_plan"])  # review M4
        trips = tx.trips_page("live", status="closed", from_day=today, to_day=today, limit=100_000)
        values = {"reconciled_at": now, "reconcile_note": note, "charges_est_paise": charges,
                  **trade_counts(trips)}  # fmt: skip
        closed = tx.day_close_get("live", today)
        if closed is not None and closed.get("read_at") is None:  # the close's own figure
            values["realised_paise"] = realised_from_trips(trips)
        tx.day_close_put("live", today, values, now)

    await asyncio.get_running_loop().run_in_executor(
        None, lambda: service.store.write(OWNER, write)
    )
    service.counts["last_reconcile_ms"] = now
    from ..reports import build_eod

    # the day report already kept says what the check found; it is not sent again
    await build_eod(service, today, now, announce=False, create=False)
    return f"live: {live.line()}; sandbox: {sandbox.line()}; {expired} ended at expiry"


def register_jobs() -> None:
    register_job("check", check_day)
