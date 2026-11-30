"""How a screen's own entries moved after they entered (M9.20, GA7.7 and GA7.8). Pure.

An entry is membership's ENTERED: a match that became a member at a run, with the price that run
recorded (the last price at the check) and the screen's conditions at the time (``rule_of``).
BACK, STILL, the first run's baseline and a match that waited for room in the list are not
entries; neither is anything a superseded run judged. ``runs.record`` keeps one ``entry`` row for
each, in the run's own transaction.

The exits (``exits``, GA7.7b) are measured from the screener's own 1-minute bars of the entry's day,
never from REST or history, on the entry's own grid (the screen's candles of N minutes, as
``candles.aggregate`` builds them with the day's pauses). For each horizon:

1. after h candles the horizon ends at ``T = candle_end + h x N``, and its exit is the close of
   the candle that ends at T: its last trade, carried from the last trade before when that candle
   had none. "close" ends at the instrument's session end: its segment's, or an expiring
   contract's own stop (``sessions.expiry_close``: from 7 Dec 2026 an index contract stops at
   15:30 on its expiry day). The day's last candle holds a closing auction's print and, from 7 Dec
   2026, an index's closing value (bars.py puts each in the cash session's last minute);
2. ``after_close``: T is after the session end, or the check itself came at or after it;
3. ``late``: T is not after the check (a late check after a restart): an exit is never earlier
   than the price it is measured from;
4. ``paused``: a pause over GAP_S (the feed's, the service's, or the instrument's own gap) touched
   the time from the check to T, or the exit candle is UNVERIFIED;
5. ``no_price``: the run recorded no price; a screen that checks after the close (timeframe
   ``after_close``) is ``next_day`` at every horizon (its exits need the next days' prices);
6. ``no_bars``: no bar of the day at or before T is kept (the day's bars were cleared first);
7. with ``now`` (today), a horizon whose candle is not closed yet is ``pending``, never measured
   and never stored. A candle is closed SETTLED_MS after its end; the day's last one also waits for
   the last moment its closing print may come.

The move is (exit - price) / price x 100 as a Decimal, two places, half up.

Nothing here reads the database, the clock or the feed: every input is an argument.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sudarshan.alerts.market.clock import Pause, paused_during, within
from sudarshan.alerts.market.sessions import AUCTION, Session, expiry_close, key_day, segment_of
from sudarshan.regimes import index_derivative

from .bars import Bar
from .candles import aggregate
from .events import contract_expiry
from .types import UNVERIFIED

#: What changes what a screen matches: where it looks, when it checks and its conditions. Its
#: name, rank, list and alerts do not.
RULE_FIELDS = ("universe", "run", "where")
RULE_CHARS = 16
#: The horizons, in the order the page shows them: after 1, 3, 5 and 10 candles, and the close.
HORIZONS = ("1", "3", "5", "10", "close")
CANDLES = {"1": 1, "3": 3, "5": 5, "10": 10}
LATE, AFTER_CLOSE, PAUSED, NO_PRICE, NO_BARS, NEXT_DAY = (
    "late", "after_close", "paused", "no_price", "no_bars", "next_day",
)  # fmt: skip
#: Why a horizon was not measured, in the order the page lists them.
REASONS = (LATE, AFTER_CLOSE, PAUSED, NO_PRICE, NO_BARS, NEXT_DAY)
#: Today's horizon whose candle has not closed yet: answered, never stored.
PENDING = "pending"
#: A candle counts as closed this long after its end: the seal's 5 s and the feed job's write of
#: the sealed minute after it (a second's tick), so its last minute is in the store.
SETTLED_MS = 10_000
MINUTE_MS = 60_000
CENT = Decimal("0.01")


def rule_of(spec: Mapping[str, Any]) -> str:
    """The screen's conditions as one short id: the first 16 hex characters of sha256 over the
    canonical JSON of its universe, its run and its conditions."""
    canonical = json.dumps(
        {name: spec.get(name) for name in RULE_FIELDS}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:RULE_CHARS]


def entry_rows(
    changes: Iterable[Any],
    *,
    screen_id: int,
    run_id: int,
    session: int,
    tf: str,
    candle: tuple[int, int],
    ran_at: int,
    rule: str,
    entered: str,
) -> list[dict[str, Any]]:
    """The ``entry`` rows of a run: one for each change whose event is ``entered`` (membership's
    ENTERED), with the price the run recorded for it."""
    return [
        {
            "screen_id": screen_id,
            "run_id": run_id,
            "session": session,
            "key": change.row.key,
            "symbol": change.row.symbol,
            "exchange": change.row.exchange,
            "tf": tf,
            "candle_start": candle[0],
            "candle_end": candle[1],
            "ran_at": ran_at,
            "price": change.row.entry_price,
            "rule": rule,
        }
        for change in changes
        if change.event == entered
    ]


# ---- the exits (GA7.7b) ----------------------------------------------------------------------
def bars_of(rows: Iterable[Mapping[str, Any]]) -> list[Bar]:
    """``bar_today`` rows as bars, oldest first."""
    found = [
        Bar(r["start"], r["o"], r["h"], r["l"], r["c"], r["v"],
            r["oi"] if r.get("oi") is not None else -1, r.get("atp") or 0, r.get("flags") or 0,
            r.get("last_trade") or r["start"])
        for r in rows
    ]  # fmt: skip
    return sorted(found, key=lambda bar: bar.start)


def session_end(key: str, symbol: str, grid: Session) -> int:
    """When the instrument stops trading on the grid's day: its segment's end, or an expiring
    contract's own stop on its expiry day, whichever is earlier."""
    segment = segment_of(key)
    expiry = contract_expiry(symbol, segment)
    if expiry is None or expiry != grid.key:
        return grid.end
    stop = expiry_close(segment, key_day(expiry), index=index_derivative(symbol))
    return grid.end if stop is None else min(grid.end, stop)


def print_until(key: str, sessions: Mapping[str, Session]) -> int | None:
    """The last moment a closing print may still change the day's last candle of ``key``: a cash
    stock's auction print or an index's closing value; None when none can come."""
    segment = segment_of(key)
    grid, auction = sessions.get(segment), sessions.get(segment + AUCTION)
    found = [
        at
        for at in (auction.auction_until if auction else None, grid.close_until if grid else None)
        if at
    ]
    return max(found) if found else None


def move(price: int, exit_price: int) -> Decimal:
    """The move from ``price`` to ``exit_price`` in percent, two places half up (never -0.00)."""
    found = ((Decimal(exit_price) - Decimal(price)) * 100 / Decimal(price)).quantize(
        CENT, ROUND_HALF_UP
    )
    return found if found else CENT * 0


def _all(why: str) -> dict[str, dict[str, Any]]:
    return {horizon: {"why": why} for horizon in HORIZONS}


def exits(
    entry: Mapping[str, Any],
    bars: Sequence[Bar],
    grid: Session | None,
    *,
    end: int | None = None,
    pauses: Sequence[Pause] = (),
    now: int | None = None,
    until: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Each horizon's exit of one entry (the module notes): ``{"p": paise, "at": T}`` measured,
    else ``{"why": reason}``. ``bars`` are the instrument's bars of the entry's day, ``grid`` its
    segment's session that day, ``end`` its own end (``session_end``), ``pauses`` the day's pauses
    that apply to it (the shared ones and its own gaps), ``now`` the moment for today's entries
    (None once the day is over) and ``until`` the last moment its closing print may come."""
    tf = str(entry.get("tf"))
    if not tf.isdigit():
        return _all(NEXT_DAY)
    price = entry.get("price")
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        return _all(NO_PRICE)
    if grid is None:
        return _all(NO_BARS)
    end = grid.end if end is None else end
    ran_at = int(entry["ran_at"])
    if ran_at >= end:
        return _all(AFTER_CLOSE)
    held = within(tuple(pauses), grid.start, end) if pauses else ()
    minutes = int(tf)
    out = {}
    for horizon in HORIZONS:
        at = (
            end
            if horizon == "close"
            else entry["candle_end"] + CANDLES[horizon] * minutes * MINUTE_MS
        )
        out[horizon] = _one(at, ran_at, end, bars, grid, minutes, held, now, until)
    return out


def _one(at, ran_at, end, bars, grid, minutes, held, now, until) -> dict[str, Any]:
    if at > end:
        return {"why": AFTER_CLOSE}
    if at <= ran_at:
        return {"why": LATE}
    if now is not None:
        settled = at + SETTLED_MS
        if at == end and until is not None:
            settled = max(settled, until + SETTLED_MS)
        if now < settled:
            return {"why": PENDING}
    if held and paused_during(held, ran_at, at):
        return {"why": PAUSED}
    candles, _forming = aggregate(bars, minutes, grid, at, held)
    last = candles[-1] if candles else None
    if last is not None and last.start < at <= last.end:  # the exit candle traded
        if last.flags & UNVERIFIED:
            return {"why": PAUSED}
        return {"p": last.c, "at": at}
    before = [bar for bar in bars if bar.end <= at]  # carried from the last trade before it
    if not before:
        return {"why": NO_BARS}
    return {"p": before[-1].c, "at": at}


def pending(found: Mapping[str, Mapping[str, Any]]) -> bool:
    """Whether a horizon still waits for its candle: such exits are answered, never stored."""
    return any(value.get("why") == PENDING for value in found.values())


__all__ = [
    "AFTER_CLOSE", "HORIZONS", "LATE", "NEXT_DAY", "NO_BARS", "NO_PRICE", "PAUSED", "PENDING",
    "REASONS", "RULE_FIELDS", "bars_of", "entry_rows", "exits", "move", "pending", "print_until",
    "rule_of", "session_end",
]  # fmt: skip
