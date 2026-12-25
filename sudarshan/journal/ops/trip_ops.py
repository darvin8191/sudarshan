"""``trips``, ``trip_get`` and ``trip_update`` (JB4, M14.1 and M14.4; design 6.2 and 7.2)."""

from __future__ import annotations

from typing import Any

from .. import actual, context
from ..book import plan_of, update_trip
from ..core import kinds
from ..core.metrics import strategy_of
from ..errors import ApiError
from ..finish import STATES, estimate_of, settlement_out
from ..schedule import schedule_for
from ..views import (
    actual_out,
    done,
    excursion_out,
    fill_out,
    leg_out,
    note_out,
    photo_out,
    ref_out,
    row_out,
    trip_out,
)
from . import op
from .common import OWNER, choice, need, text, whole, work

DAY_LOW, DAY_HIGH = 19_700_101, 29_991_231
LIMIT_DEFAULT, LIMIT_MAX = 100, 500
#: Fetched before the filters that are not columns (strategy, tag), so a page still fills.
OVERFETCH = 4
TRIP_FIELDS = ("strategy_override", "setup_id", "risk_paise", "notes", "mistakes", "checklist",
               "mood", "own_open_u", "own_open_day", "settle_level_u")  # fmt: skip


@op("trips")
async def trips(ctx, args):
    store = need(ctx)
    mode = choice(args, "mode", kinds.MODES, "live")
    status = choice(args, "status", kinds.TRIP_STATUSES, None)
    before = whole(args, "before", low=0, default=None)
    limit = whole(args, "limit", low=1, high=LIMIT_MAX, default=LIMIT_DEFAULT)
    strategy = text(args, "strategy", limit=kinds.LIMITS["strategy_name"], default=None)
    tag = whole(args, "tag", low=1, default=None)
    playbook = whole(args, "playbook", low=1, default=None)
    start = whole(args, "from", low=DAY_LOW, high=DAY_HIGH, default=None)
    end = whole(args, "to", low=DAY_LOW, high=DAY_HIGH, default=None)
    # ``before`` is the last row's close: a later page holds closed trips only (the open ones
    # led the first page). An orphan is listed only when asked for by its status.
    if before is not None and status is None:
        status = "closed"
    hidden = () if status is not None else ("orphan",)
    filtered = strategy is not None or tag is not None or bool(hidden)
    # "closed" is every trade with a result, whichever way it ended: one held to its contract's
    # expiry and one opened before the journal are among the closed trades of their day once
    # their missing part is known. Asked for by their own status, only those still waiting.
    finished = status == "closed"
    waiting = status in STATES

    def read(tx):
        rows = tx.trips_page(
            mode, status=None if finished else status, before_ms=before, from_day=start,
            to_day=end, setup_id=playbook, limit=limit * OVERFETCH if filtered else limit,
            finished=finished, waiting=waiting,
        )  # fmt: skip
        rows = [r for r in rows if r["status"] not in hidden]
        if strategy is not None:
            rows = [r for r in rows if strategy_of(r).casefold() == strategy.casefold()]
        notes = tx.notes_of(r["id"] for r in rows)
        if tag is not None:
            rows = [r for r in rows if tag in (notes.get(r["id"]) or {}).get("mistakes", [])]
        return [row_out(r, notes.get(r["id"])) for r in rows[:limit]]

    return await work(lambda: store.read(OWNER, read))


def charges_note(tx, row, legs, sched) -> str | None:
    """Why a live trade still carries the estimate, when the reason is one the owner cannot
    see: Upstox answered for its day by the month only, and the journal does not cover that
    month whole. None for every other trade, and always while ``sched`` is None (the tax
    switch is off: nothing is read of Upstox's charges)."""
    if sched is None or row["mode"] != actual.LIVE or row.get("charges_actual_paise") is not None:
        return None
    days = {int(leg["day"]) for leg in legs}
    segments = {actual.SEGMENT_OF.get(leg["exchange"]) for leg in legs} - {None}

    def covered(first: int, last: int) -> bool:
        return actual.covers(tx, actual.trading_days_of(sched, first, last))

    return actual.MONTH_ONLY if actual.month_only(tx, days, segments, covered) else None


@op("trip_get")
async def trip_get(ctx, args):
    store = need(ctx)
    trip_id = whole(args, "id", low=1)
    sched = schedule_for(ctx) if getattr(getattr(ctx, "settings", None), "tax", False) else None

    def read(tx):
        row = tx.get("round_trip", trip_id)
        if row is None:
            return None
        legs = tx.legs_of(trip_id)
        refs = tx.order_refs(row["mode"], {leg["order_id"] for leg in legs})
        fills = tx.fills_by_trade(row["mode"], [leg["trade_id"] for leg in legs])
        charges = estimate_of(tx, row, plan_of(tx))
        entry = next((leg for leg in legs if leg["leg_role"] == "entry"), None)
        first_ref = refs.get(entry["order_id"]) if entry else None
        mine: dict[str, int] = {}
        for leg in legs:
            mine[leg["trade_id"]] = mine.get(leg["trade_id"], 0) + int(leg["leg_qty"])
        seen: set[str] = set()
        executed = []
        for leg in legs:
            if leg["trade_id"] in fills and leg["trade_id"] not in seen:
                seen.add(leg["trade_id"])
                fill = fills[leg["trade_id"]]
                # A reversal's fill is in two trades: how much of it is this one's.
                executed.append({**fill_out(fill, refs.get(fill["order_id"])),
                                 "trip_qty": mine[leg["trade_id"]]})  # fmt: skip
        return {
            **trip_out(row),
            "legs": [leg_out(leg) for leg in legs],
            "fills": executed,
            "note": note_out(tx.note_of(trip_id)),
            "excursion": excursion_out(row),
            "charges": charges,
            "charges_actual": actual_out(row),
            "charges_note": charges_note(tx, row, legs, sched),
            "settlement": settlement_out(tx, row, plan_of(tx)),
            "photos": [photo_out(p) for p in tx.photos_of(trip_id)],
            "context": context.shown(ctx, tx.contexts_of([trip_id]).get(trip_id)),
            "latency_ms": (first_ref or {}).get("rtt_ms"),
            "orders": [ref_out(refs[o]) for o in sorted(refs)],
        }

    found = await work(lambda: store.read(OWNER, read))
    if found is None:
        raise ApiError(
            404, "not_found", "This trade is not in the journal any more. Open the list again."
        )
    return found


@op("trip_update")
async def trip_update(ctx, args):
    store = need(ctx)
    trip_id = whole(args, "id", low=1)
    version = whole(args, "version", low=1)
    changes: dict[str, Any] = {k: args[k] for k in TRIP_FIELDS if k in args}
    now = ctx.clock()
    new_version = await work(
        lambda: store.write(OWNER, lambda tx: update_trip(tx, trip_id, version, changes, now))
    )
    return done(trip_id, new_version)
