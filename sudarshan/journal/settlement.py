"""Where the settlement value of an expiry day comes from (v0.26.0; M14.1, M14.3).

``finish.py`` turns a value into results; this module finds the value in what the server records,
and nothing else: no new socket, no question to Upstox.

* **The last half hour's average** (expiries from 7 Dec 2026, ``core/settle.py`` RULES): the
  underlying's values from 15:00 to 15:30 in the price feed's own recording of the day
  (``ticks/<day>.jsonl.gz``, kept 7 days), read in one pass on the recording's own thread at the
  lowest priority (``jobs/excursion.py`` ``Scanner``). The feed follows NIFTY 50 and NIFTY BANK
  all day; on an expiry day the journal claims the underlying of every contract it holds to it
  (``expiring_keys``, for ``feedlink.py``), so another index or a stock is recorded too.
* **The official close** (earlier expiries): the previous close the feed's tick names (``cp``)
  while that is the expiry day, else, for NIFTY, the portfolio's own record of index closes once
  the next session has settled it.
* **Neither**: the value is not known. The trade says so and its sheet asks the owner, whose entry
  is kept apart, never replaced, and comes first (``owner_value``).

``end_and_settle`` is what the day's jobs call (the close at 15:50, the close check at 16:05, the
22:00 catch-up): it ends the trades whose contract stopped, looks for the values still needed, and
finishes every trade they serve. A look that finds nothing in a past day's recording is not made
again until the service starts again.
"""

from __future__ import annotations

import asyncio
import gzip
import logging
import zlib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from sudarshan.alerts.market import sessions

from . import actual, finish
from .book import expire_open, plan_of, replay_due
from .core import settle
from .core.money import ist_day, to_date, to_day
from .core.words import plural
from .feedlink import tick_point
from .openalgo_ro import RecordsUnavailable, records_for
from .portfolio import PortfolioUnavailable, link_for
from .schedule import schedule_for
from .store import Scope, Tx

log = logging.getLogger("sudarshan.journal")

OWNER = Scope.owner()
#: Where the master lists the underlying of a derivatives exchange's contracts: an index first.
PLACES = {"NFO": ("NSE_INDEX", "NSE"), "BFO": ("BSE_INDEX", "BSE")}
#: The two the feed always follows, for when the master cannot be read.
KNOWN = {("NFO", "NIFTY"): "NSE_INDEX|Nifty 50", ("NFO", "BANKNIFTY"): "NSE_INDEX|Nifty Bank"}
#: The portfolio's record of index closes, by the index it is of.
BENCHMARK = {"NSE_INDEX|Nifty 50": "nifty50"}
#: The portfolio puts the official close in place this soon after the next session starts.
SETTLED_AFTER_MS = 30 * 60_000
#: Values are read from this long before the half hour: the one in force when it starts.
LEAD_MS = settle.MAX_GAP_MS
#: Lines read between two looks at the stop flag.
STOP_EVERY = 10_000

Need = tuple[int, str, str]  # (expiry day, exchange, underlying)


async def _thread(fn):
    return await asyncio.get_running_loop().run_in_executor(None, fn)


# ---- the underlying's instrument ---------------------------------------------------------------
async def underlying_key(service: Any, exchange: str, underlying: str) -> str | None:
    """The feed's key of a contract's underlying, from the master (kept once found); None when
    this exchange's underlyings are not followed here, or the master does not list it."""
    known = service.parts.setdefault("underlying_keys", {})
    if (exchange, underlying) in known:
        return known[(exchange, underlying)]
    places = PLACES.get(exchange)
    if places is None:
        return None
    try:
        found = await _thread(
            lambda: records_for(service).instrument_by_symbol([(underlying, p) for p in places])
        )
    except RecordsUnavailable:
        return KNOWN.get((exchange, underlying))
    for place in places:
        if (underlying, place) in found:
            known[(exchange, underlying)] = found[(underlying, place)].key
            return known[(exchange, underlying)]
    return KNOWN.get((exchange, underlying))


async def expiring_keys(service: Any, trips: Iterable[Mapping[str, Any]], today: int) -> list[str]:
    """The underlyings to claim at the feed today: of each open contract whose symbol expires
    today, so that its last half hour is in the recording."""
    from .core.pairing import symbol_expiry

    wanted = sorted({
        (trip["exchange"], contract.underlying)
        for trip in trips
        if symbol_expiry(trip["symbol"]) == today
        and (contract := finish.contract_of(trip)) is not None
    })  # fmt: skip
    keys = [await underlying_key(service, exchange, name) for exchange, name in wanted]
    return [key for key in dict.fromkeys(keys) if key]


# ---- the recording -----------------------------------------------------------------------------
def values_of(path: Path, keys: Iterable[str], start_ms: int, end_ms: int,
              stopping: Any = None) -> dict[str, list[tuple[int, int]]] | None:  # fmt: skip
    """Each key's ``(ms, price_u)`` from ``start_ms`` to ``end_ms`` in a day's recording; None
    with no file. One pass, only the lines of a wanted key parsed, ended once every key has a
    value past ``end_ms``."""
    from .jobs.excursion import key_of

    found: dict[str, list[tuple[int, int]]] = {key: [] for key in keys}
    wanted = {key.encode(): key for key in found}
    past: set[str] = set()
    try:
        with gzip.open(path, "rb") as recording:
            try:
                for n, raw in enumerate(recording, 1):
                    if stopping is not None and not n % STOP_EVERY and stopping.is_set():
                        break
                    key = wanted.get(key_of(raw) or b"")
                    if key is None:
                        continue
                    point = tick_point(raw.strip())
                    if point is None:
                        continue
                    if point[0] >= end_ms:
                        past.add(key)
                        if len(past) == len(found):
                            break
                    elif point[0] >= start_ms:
                        found[key].append(point)
            except (EOFError, gzip.BadGzipFile, zlib.error):
                log.warning("the day's recording ends mid-write: read up to there")
    except FileNotFoundError:
        return None
    return found


async def half_hours(service: Any, day: int,
                     keys: Iterable[str]) -> dict[str, settle.Average]:  # fmt: skip
    """The average of ``day``'s last half hour of continuous trading for each key the recording
    covers well enough."""
    from .jobs.excursion import Scanner

    plan, d = schedule_for(service), to_date(day)
    span = sessions.session("NSE_INDEX", d, trading_day=plan.trading(d),
                            window=plan.calendar.day_window(d))  # fmt: skip
    if span is None or service.clock() < span.end:
        return {}
    path = Path(service.settings.ticks_dir) / f"{d.isoformat()}.jsonl.gz"
    start = span.end - settle.WINDOW_MS - LEAD_MS
    scanner = service.part("scanner", lambda svc: Scanner())
    found = await scanner.call(values_of, path, sorted(set(keys)), start, span.end)
    made = {key: settle.half_hour(points, span.end) for key, points in (found or {}).items()}
    return {key: average for key, average in made.items() if average is not None}


# ---- the official close --------------------------------------------------------------------------
async def official_close(service: Any, day: int, key: str) -> int | None:
    """The official close of ``key`` on ``day``, or None when nothing here names it."""
    from .periods import cp_close, feed_tick

    plan = schedule_for(service)
    named = cp_close(plan, await feed_tick(service, key))
    if named is not None and named[0] == day:
        return named[1]
    index = BENCHMARK.get(key)
    if index is None or not _settled(plan, day, service.clock()):
        return None
    try:
        answer = await link_for(service).benchmark_closes(index, day, day)
    except PortfolioUnavailable:
        return None
    if answer.get("state") != "ok":
        return None
    for close in answer.get("closes") or []:
        if isinstance(close, Mapping) and close.get("day") == day:
            value = close.get("close_u")
            return value if isinstance(value, int) and value > 0 else None
    return None


def _settled(plan: Any, day: int, now: int) -> bool:
    """Whether a trading day after ``day`` has run long enough for the portfolio to have put
    the official close of ``day`` in place of the last value it saw."""
    today = to_date(ist_day(now))
    if to_day(today) <= day:
        return False
    previous = plan.previous_trading_days(today, 1)
    if previous and to_day(previous[0]) > day:
        return True
    start = plan.first_start(today)
    return start is not None and now >= start + SETTLED_AFTER_MS


# ---- finding what is needed --------------------------------------------------------------------
def value_arrived(tx: Tx, need: Need, now: int) -> int:
    """Finish every trade the settlement value of ``need`` serves, and share the expiry day's
    actual charges again when Upstox has answered for it (an exercise takes a part of them).
    Returns how many trades have a result."""
    day, exchange, underlying = need
    trips = [
        trip for trip in tx.trips_expired(day=day, exchange=exchange)
        if (found := finish.contract_of(trip)) is not None and found.underlying == underlying
    ]  # fmt: skip
    plan = plan_of(tx)
    done = finish.apply(tx, [int(t["id"]) for t in trips], plan, now)
    live = [int(t["id"]) for t in trips if t["mode"] == actual.LIVE]
    if live:
        actual.after_replay(tx, actual.LIVE, [day], live, plan, now)
    return done


async def settle_waiting(service: Any, now: int) -> str | None:
    """Look for the settlement value of every trade that ended at expiry and has none yet, keep
    what is found and finish the trades; the job log's line, or None with nothing to look for."""
    from .reports import refigure_day

    store = service.store

    def read(tx):
        needs: dict[Need, bool] = {}
        for trip in tx.trips_expired(waiting=True):
            contract = finish.contract_of(trip)
            if contract is None:
                continue
            need = (int(trip["expired_day"]), str(trip["exchange"]), contract.underlying)
            if need not in needs:
                kept = tx.settlements_of(need[1], need[2], need[0])
                needs[need] = settle.rule_on(need[0]).basis in kept
        return needs

    needs = await _thread(lambda: store.read(OWNER, read))
    if not needs:
        return None
    tried = service.parts.setdefault("settle_tried", set())
    found: dict[Need, tuple[int, int | None, int | None]] = {}
    averages: dict[int, dict[str, Need]] = {}
    for need, have in needs.items():
        if have or need in tried:
            continue
        key = await underlying_key(service, need[1], need[2])
        if key is None:
            continue
        if settle.rule_on(need[0]).basis == settle.HALF_HOUR:
            averages.setdefault(need[0], {})[key] = need
        elif (close := await official_close(service, need[0], key)) is not None:
            found[need] = (close, None, None)
    today = ist_day(now)
    for day, keys in sorted(averages.items()):
        made = await half_hours(service, day, keys)
        for key, need in keys.items():
            if key in made:
                found[need] = (made[key].level_u, made[key].low_u, made[key].high_u)
            elif day < today:
                tried.add(need)  # that day's recording says no more tomorrow than today

    def write(tx):
        for need, (level, low, high) in found.items():
            tx.settlement_put(need[1], need[2], need[0], settle.rule_on(need[0]).basis, level,
                              now, low, high)  # fmt: skip
        done = sum(value_arrived(tx, need, now) for need in needs)
        # An earlier day's report has what came since; today's is the calling job's to write.
        for day in {need[0] for need in found if need[0] < today}:
            refigure_day(tx, day, now)
        return done

    done = await _thread(lambda: store.write(OWNER, write))
    left = sum(1 for need, have in needs.items() if not have and need not in found)
    line = (
        f"expiry: {plural(len(found), 'settlement value')} found, {plural(done, 'trade')} finished"
    )
    return line + (f", {left} still to be typed by the owner" if left else "")


async def end_and_settle(service: Any, now: int) -> tuple[int, str]:
    """End the trades whose contract stopped trading and finish what can be finished; how many
    ended, and the job log's line. A fault in the look leaves the trades ended and unfinished,
    never the caller's day undone: it is looked again by the day's next job."""
    try:
        await replay_due(service, now)  # before a trade ends on what an upgrade left of it
    except Exception:
        log.exception("the instruments an upgrade left were not paired again; the next job does")
    ended = await expire_open(service, now)
    try:
        line = await settle_waiting(service, now)
    except Exception:
        log.exception("the settlement values could not be looked for; the next job looks again")
        line = "expiry: not looked for"
    return ended, line or ""


def owner_value(tx: Tx, trip: Mapping[str, Any], level_u: int | None, now: int) -> None:
    """Keep (or with None take away) the owner's own settlement value for the underlying and
    expiry day of ``trip``, finish every trade it serves and bring that day's report to it."""
    from .reports import refigure_day

    contract = finish.contract_of(trip)
    if contract is None or trip.get("expired_day") is None:
        return
    need = (int(trip["expired_day"]), str(trip["exchange"]), contract.underlying)
    tx.settlement_put(need[1], need[2], need[0], finish.OWNER, level_u, now)
    value_arrived(tx, need, now)
    refigure_day(tx, need[0], now)
