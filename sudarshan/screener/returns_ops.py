"""The ``returns`` op: how a screen's own entries moved after they entered (M9.20, GA7.8a).

``GET /screens/<id>/returns?days=&all=`` answers ``forward.report`` for the screen's entries in
the last 10, 30 or 100 sessions (30 when none is named; never older than the runs kept), under its
current conditions unless ``all``. An entry not measured yet (today's) is measured here, on the
fly, from ``bar_today`` by the same rule the job keeps, so only candles already closed count
(S4). It reads the store and the calendar files only: never the feed, OpenAlgo or REST. The
whole answer is worked out within a 1 s budget, or the owner reads a sentence to try again.

The service's loop never waits for this work, so a busy screen's tab holds up no bar, run or
alert of any screen. The store is read in reads the loop awaits (``ScreenerStore.aread``), the
day's bars a slice at a time (``SLICE_S``), so the feed's sealed bars and the runs are written
between two slices. The exits and the report are worked out in a worker thread
(``asyncio.to_thread``) from plain rows. The budget is checked after each read and before each
entry, so the work stops once it is spent.
"""

from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.autologin.schedule import IST

from . import forward, forward_job
from .migrations import ENTRIES_SINCE
from .ops import ApiError, op
from .screen_ops import _int, _store
from .store import OWNER, NotFound, StoreError, Tx, _session_of
from .types import AFTER_CLOSE, MARKET_CLOSE, MARKET_OPEN

#: The time the answer may take, on an injectable clock (``ctx.monotonic``).
BUDGET_S = 1.0
#: How long one read of the day's bars may hold the store thread, on the real clock: one
#: instrument's bars, then the next ones until this is spent.
SLICE_S = 0.01
WORDS = {
    "period": "Pick 10, 30 or 100 sessions.",
    "too_long": "This took too long to work out. Try again in a minute.",
    # most of today's entries were not worked out when the budget ended: a retry cannot do better
    # until the day's job has measured and kept them (v0.18.0 verifier V2)
    "too_many": (
        "This screen has too many of today's entries to work out during the day. They are "
        f"measured after {forward_job.MEASURE_AT_MIN // 60}:{forward_job.MEASURE_AT_MIN % 60:02d}."
    ),
}


def period_from(calendar: Any, today: date, days: int, keep_days: int) -> int:
    """The first of the last ``days`` trading sessions up to today, never before the oldest day
    the runs are kept for."""
    oldest = today - timedelta(days=keep_days)
    day, found = today, 0
    while day >= oldest:
        if calendar.is_trading_day(day):
            found += 1
            if found == days:
                return day_key(day)
        day -= timedelta(days=1)
    return day_key(oldest)


def _tf(spec: Mapping[str, Any]) -> str:
    """The timeframe the page is told: a market open's checks are on a 1-minute candle, and a
    market close's entries wait for the next days as an after-close screen's do."""
    run = spec.get("run") or {}
    on = run.get("on")
    if on in (MARKET_CLOSE, AFTER_CLOSE):
        return AFTER_CLOSE
    return "1" if on == MARKET_OPEN else str(run.get("tf", 15))


def _days(args: Mapping[str, Any]) -> int:
    days = args.get("days")
    if days is None:
        return forward.DEFAULT_PERIOD
    if days.__class__ is not int or days not in forward.PERIODS:
        raise ApiError.of("bad_request", WORDS["period"])
    return days


async def _read(store: Any, fn: Callable[[Tx], Any]) -> Any:
    """``fn(tx)`` on the store thread, awaited; the store's refusals become the contract's
    codes."""
    try:
        return await store.aread(OWNER, fn)
    except NotFound as exc:
        raise ApiError.of("not_found", str(exc)) from None
    except StoreError as exc:
        raise ApiError.of("unavailable", str(exc)) from None


def _slice(tx: Tx, *, keys: Sequence[str], session: int) -> dict[str, list]:
    """The day's bars of the first of ``keys``, and of the next ones until SLICE_S is spent."""
    began, out = time.monotonic(), {}
    for key in keys:
        out[key] = forward_job.day_bars(tx, key, session)
        if time.monotonic() - began >= SLICE_S:
            break
    return out


async def measured(
    store: Any,
    found: list[dict],
    pauses: Mapping[int, tuple],
    calendar: Any,
    now: int,
    check: Callable[[], None],
    progress: dict[str, int] | None = None,
) -> list[dict]:
    """``found`` with each entry not measured yet worked out on the fly, a day at a time and a
    slice of its instruments at a time: their bars read on the store thread, their entries' exits
    worked out in a worker thread. ``progress`` counts the entries to work out and those done."""
    open_by_day: dict[int, dict[str, list[dict]]] = {}
    progress = {} if progress is None else progress
    for entry in found:
        if entry["measured_at"] is None:
            open_by_day.setdefault(entry["session"], {}).setdefault(entry["key"], []).append(entry)
    progress["open"] = sum(len(e) for by_key in open_by_day.values() for e in by_key.values())
    progress["done"] = 0
    worked: dict[int, dict] = {}
    for session, by_key in open_by_day.items():
        sessions = forward_job.sessions_on(calendar, key_day(session))
        shared, own = pauses[session]
        keys = tuple(by_key)
        while keys:
            bars = await _read(store, functools.partial(_slice, keys=keys, session=session))
            check()
            keys = keys[len(bars) :]
            entries = [entry for key in bars for entry in by_key[key]]
            done = await asyncio.to_thread(
                forward_job.exits_from, entries, bars, shared, own, sessions, now, check=check
            )
            worked.update((entry["id"], exits) for entry, exits in done)
            progress["done"] = len(worked)
    return [{**e, "exits": worked[e["id"]]} if e["id"] in worked else e for e in found]


@op("returns")
async def returns(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    days = _days(args)
    show_all = bool(args.get("all"))
    store = _store(ctx)
    clock = getattr(ctx, "monotonic", None) or time.monotonic
    started = clock()

    def check() -> None:
        """Past the budget the work stops, and the owner reads a sentence to try again."""
        if clock() - started > BUDGET_S:
            raise ApiError.of("unavailable", WORDS["too_long"])

    now = ctx.clock()
    calendar = ctx.ensure_calendar()
    today = datetime.fromtimestamp(now / 1000, IST).date()
    since = period_from(calendar, today, days, ctx.settings.keep_days)

    def head(tx: Tx):
        row = tx.screen(screen_id)
        if row is None:
            raise NotFound()
        found = tx.entries_of(screen_id, since)
        kept = tx.meta_get(ENTRIES_SINCE)
        days_open = {entry["session"] for entry in found if entry["measured_at"] is None}
        return row, found, kept, {s: forward_job.pauses_of(tx, s) for s in days_open}

    row, found, kept, pauses = await _read(store, head)
    check()
    progress: dict[str, int] = {}
    try:
        found = await measured(store, found, pauses, calendar, now, check, progress)
    except ApiError as exc:
        if exc.message == WORDS["too_long"] and progress.get("done", 0) * 2 < progress.get(
            "open", 0
        ):
            raise ApiError.of("unavailable", WORDS["too_many"]) from None
        raise
    answer = await asyncio.to_thread(
        forward.report,
        found,
        screen_id=screen_id,
        rule=forward.rule_of(row["spec"]),
        tf=_tf(row["spec"]),
        days=days,
        show_all=show_all,
        period_from=since,
        counting_since=_session_of(int(kept)) if kept and kept.isdigit() else None,
        now=now,
    )
    check()
    return answer


__all__ = ["BUDGET_S", "SLICE_S", "period_from", "returns"]
