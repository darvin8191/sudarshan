"""The exits of each entry, worked out from the screener's own bars (M9.20, GA7.7b).

Two moments, one way (``measure``): the entries of one trading day are measured with that day's
sessions from the calendar, its bars from ``bar_today`` and its pauses from the store (the feed's,
the service's and each instrument's own gaps, kept 7 days), in one write transaction.

- The job (``run_forward``): on a trading day, at its first tick at or after 16:15 IST (after the
  16:05 checks of the screens that check after the close), the day's entries not measured yet.
  It keeps looking each tick that evening, so an entry a screen edited after the close made is
  measured too. A holiday does nothing.
- Before the day's bars go (``measure_before``, from ``runtime.LiveSource._restore``: a start, or
  midnight): every entry of an earlier day not measured yet, from the bars about to be cleared.
  A stop that day is a pause from the service's last seen mark to the end of the session, so no
  minute it did not see is read as a quiet one. An entry whose bars are gone already is
  ``no_bars`` at every horizon it could have been measured at.

An entry with a horizon whose candle has not closed yet is left for a later tick, so nothing
pending is ever stored. Only the store is read: no feed, no OpenAlgo, no REST.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from sudarshan.alerts.market.clock import Pause
from sudarshan.alerts.market.sessions import day_key, epoch_ms, key_day, segment_of, sessions_of
from sudarshan.autologin.schedule import IST

from . import events, forward
from .bars import Bar
from .history.after import INDEX_KEY  # M9.20 D4: the index beside each entry
from .store import OWNER, StoreError, Tx

log = logging.getLogger("sudarshan.screener")

#: The job measures the day's entries from this minute of a trading day (16:15 IST).
MEASURE_AT_MIN = 16 * 60 + 15
TICK_S = 30.0


def sessions_on(calendar: Any, day) -> dict:
    """The exchange's sessions on ``day`` from the calendar files (X11)."""
    return sessions_of(
        day, trading_day=calendar.is_trading_day(day), window=events.day_window(calendar, day)
    )


def pauses_of(tx: Tx, session: int) -> tuple[list[Pause], dict[str, list[Pause]]]:
    """The day's pauses as the store keeps them: the shared ones, and each instrument's own."""
    shared: list[Pause] = []
    own: dict[str, list[Pause]] = {}
    for row in tx.pauses(session):
        pause = Pause(row["start"], row["end"], row["why"])
        if row.get("key"):
            own.setdefault(row["key"], []).append(pause)
        else:
            shared.append(pause)
    return shared, own


def day_bars(tx: Tx, key: str, session: int) -> list[Bar]:
    """One instrument's bars of the day of ``session``, as ``bar_today`` holds them."""
    day = key_day(session)
    since, until = epoch_ms(day, 0), epoch_ms(day + timedelta(days=1), 0)
    return forward.bars_of(r for r in tx.bars(key) if since <= r["start"] < until)


def with_stop(shared: list[Pause], sessions: Mapping[str, Any], seen: int | None) -> list[Pause]:
    """``shared`` and, when the service's last seen mark is before the session's end, its stop:
    a pause from that mark (``seen``) on."""
    if seen is not None and sessions:
        start = min(s.start for s in sessions.values())
        if seen < max(s.end for s in sessions.values()):
            return [*shared, Pause(max(seen, start), None, "service")]
    return shared


def exits_from(
    entries: Sequence[Mapping[str, Any]],
    bars: Mapping[str, Sequence[Bar]],
    shared: Sequence[Pause],
    own: Mapping[str, Sequence[Pause]],
    sessions: Mapping[str, Any],
    now: int,
    *,
    check: Callable[[], None] | None = None,
    bench: Sequence[Bar] = (),
) -> list[tuple[Mapping[str, Any], dict[str, dict[str, Any]]]]:
    """Each entry (all of one day) with its exits, from its instrument's bars (``bars``, by key)
    and the day's pauses, NIFTY 50's level beside each (``bench``, its bars of the day). Pure: it
    reads nothing, so it runs on any thread. ``check`` is called before each entry and raises to
    stop (the returns op's budget)."""
    out = []
    for entry in entries:
        if check is not None:
            check()
        key = entry["key"]
        grid = sessions.get(segment_of(key))
        found = forward.exits(
            entry,
            bars[key],
            grid,
            end=forward.session_end(key, entry["symbol"], grid) if grid is not None else None,
            pauses=(*shared, *own.get(key, ())),
            now=now,
            until=forward.print_until(key, sessions),
        )
        out.append((entry, forward.with_index(entry, found, bench)))
    return out


def bench_bars(tx: Tx, entries: Sequence[Mapping[str, Any]], session: int) -> list[Bar]:
    """NIFTY 50's bars of the day, when an entry of it noted the index's level (M9.20 D4)."""
    if not any(entry.get("bench") is not None for entry in entries):
        return []
    return day_bars(tx, INDEX_KEY, session)


def worked_out(
    tx: Tx,
    entries: Sequence[Mapping[str, Any]],
    sessions: Mapping[str, Any],
    now: int,
    *,
    seen: int | None = None,
) -> list[tuple[Mapping[str, Any], dict[str, dict[str, Any]]]]:
    """Each entry (all of one day) with its exits, read from the store and worked out; ``seen``
    is the service's last seen mark when it may have stopped that day."""
    if not entries:
        return []
    session = entries[0]["session"]
    shared, own = pauses_of(tx, session)
    bars = {key: day_bars(tx, key, session) for key in dict.fromkeys(e["key"] for e in entries)}
    return exits_from(
        entries, bars, with_stop(shared, sessions, seen), own, sessions, now,
        bench=bench_bars(tx, entries, session),
    )  # fmt: skip


def measure(
    tx: Tx,
    entries: Sequence[Mapping[str, Any]],
    sessions: Mapping[str, Any],
    now: int,
    *,
    seen: int | None = None,
) -> int:
    """Work out and keep the exits of ``entries`` (all of one day); an entry with a horizon not
    closed yet is left for later. The number kept."""
    kept = 0
    for entry, found in worked_out(tx, entries, sessions, now, seen=seen):
        if forward.pending(found):
            continue
        tx.entry_exits_put(entry["id"], found, now)
        kept += 1
    return kept


def measure_before(tx: Tx, today: int, calendar: Any, now: int, seen: int | None) -> int:
    """Every entry of a day before ``today`` not measured yet, from the bars about to be cleared
    (``runtime.LiveSource._restore``, in its own transaction). A failure is logged and nothing is
    kept: the bars are cleared all the same, and those entries are ``no_bars`` after."""
    try:
        found = tx.entries_open(before=today)
        days: dict[int, list] = {}
        for entry in found:
            days.setdefault(entry["session"], []).append(entry)
        kept = 0
        for session, entries in sorted(days.items()):
            kept += measure(tx, entries, sessions_on(calendar, key_day(session)), now, seen=seen)
    except (SQLAlchemyError, OSError):
        raise  # the store's own failure: the whole transaction is refused, as before
    except Exception:
        log.exception("the exits of earlier days' entries could not be worked out")
        return 0
    if kept:
        log.info("worked out the exits of %d entries of earlier days", kept)
    return kept


def measure_today(store: Any, calendar: Any, now: int) -> int:
    """The job's tick: from 16:15 on a trading day, the day's entries not measured yet."""
    moment = datetime.fromtimestamp(now / 1000, IST)
    if moment.hour * 60 + moment.minute < MEASURE_AT_MIN:
        return 0
    day = moment.date()
    if not calendar.is_trading_day(day):
        return 0
    session = day_key(day)
    if not store.read(OWNER, lambda tx: tx.entries_open(session=session)):
        return 0
    sessions = sessions_on(calendar, day)
    kept = store.write(
        OWNER, lambda tx: measure(tx, tx.entries_open(session=session), sessions, now)
    )
    if kept:
        log.info("worked out the exits of %d of today's entries", kept)
    return kept


async def run_forward(service, *, tick_s: float = TICK_S) -> None:
    """The job: today's exits from 16:15 (``measure_today``), every ``tick_s``."""
    if service.store is None:
        return
    calendar = service.ensure_calendar()
    while True:
        try:
            measure_today(service.store, calendar, service.clock())
        except StoreError:
            log.exception("today's exits could not be worked out; trying again shortly")
        except Exception:
            log.exception("the exits job failed on a tick")
        await asyncio.sleep(tick_s)


__all__ = [
    "MEASURE_AT_MIN", "day_bars", "exits_from", "measure", "measure_before", "measure_today",
    "run_forward", "with_stop",
]  # fmt: skip
