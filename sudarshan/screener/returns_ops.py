"""The ``returns`` op: how a screen's own entries moved after they entered (M9.20, GA7.8a).

``GET /screens/<id>/returns?days=&all=`` answers ``forward.report`` for the screen's entries in
the last 10, 30 or 100 sessions (30 when none is named; never older than the runs kept), under its
current conditions unless ``all``. An entry not measured yet (today's) is measured here, on the
fly, from ``bar_today`` by the same rule the job keeps, so only candles already closed count
(S4). It reads the store and the calendar files only: never the feed, OpenAlgo or REST. The
whole answer is worked out within a 1 s budget, or the owner reads a sentence to try again.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.autologin.schedule import IST

from . import forward, forward_job
from .migrations import ENTRIES_SINCE
from .ops import ApiError, op
from .screen_ops import _int, _store, _translate
from .store import OWNER, NotFound, Tx, _session_of

#: The time the answer may take, on an injectable clock (``ctx.monotonic``).
BUDGET_S = 1.0
WORDS = {
    "period": "Pick 10, 30 or 100 sessions.",
    "too_long": "This took too long to work out. Try again in a minute.",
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
    run = spec.get("run") or {}
    return "after_close" if run.get("on") == "after_close" else str(run.get("tf", 15))


def _days(args: Mapping[str, Any]) -> int:
    days = args.get("days")
    if days is None:
        return forward.DEFAULT_PERIOD
    if days.__class__ is not int or days not in forward.PERIODS:
        raise ApiError.of("bad_request", WORDS["period"])
    return days


def measured(tx: Tx, found: list[dict], calendar: Any, now: int) -> list[dict]:
    """``found`` with each entry not measured yet worked out on the fly, a day at a time."""
    open_by_day: dict[int, list[dict]] = {}
    for entry in found:
        if entry["measured_at"] is None:
            open_by_day.setdefault(entry["session"], []).append(entry)
    worked: dict[int, dict] = {}
    for session, entries in open_by_day.items():
        sessions = forward_job.sessions_on(calendar, key_day(session))
        for entry, exits in forward_job.worked_out(tx, entries, sessions, now):
            worked[entry["id"]] = exits
    return [{**e, "exits": worked[e["id"]]} if e["id"] in worked else e for e in found]


@op("returns")
async def returns(ctx, args: Mapping[str, Any]) -> dict[str, Any]:
    screen_id = _int(args, "id")
    days = _days(args)
    show_all = bool(args.get("all"))
    store = _store(ctx)
    clock = getattr(ctx, "monotonic", None) or time.monotonic
    started = clock()
    now = ctx.clock()
    calendar = ctx.ensure_calendar()
    today = datetime.fromtimestamp(now / 1000, IST).date()
    since = period_from(calendar, today, days, ctx.settings.keep_days)

    def read(tx: Tx):
        row = tx.screen(screen_id)
        if row is None:
            raise NotFound()
        found = measured(tx, tx.entries_of(screen_id, since), calendar, now)
        kept = tx.meta_get(ENTRIES_SINCE)
        return row, found, int(kept) if kept and kept.isdigit() else None

    row, found, kept = _translate(lambda: store.read(OWNER, read))
    if clock() - started > BUDGET_S:
        raise ApiError.of("unavailable", WORDS["too_long"])
    answer = forward.report(
        found,
        screen_id=screen_id,
        rule=forward.rule_of(row["spec"]),
        tf=_tf(row["spec"]),
        days=days,
        show_all=show_all,
        period_from=since,
        counting_since=_session_of(kept) if kept is not None else None,
        now=now,
    )
    if clock() - started > BUDGET_S:
        raise ApiError.of("unavailable", WORDS["too_long"])
    return answer


__all__ = ["BUDGET_S", "period_from", "returns"]
