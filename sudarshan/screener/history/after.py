"""How an entry moved over the sessions after it, and NIFTY 50 over the same ones (M9.20, D4). Pure:
forward.py's report counts them beside the same-day horizons.

- After n sessions (1, 2, 3, 5) the exit is the close of the n-th session after the entry's own.
  The sessions are the ones NIFTY 50 itself traded in, as its past days hold them, so a holiday
  is no session and a special Sunday is one; a day counts once it is closed and read, and until
  then the horizon is still to come (``pending``).
- A share that did not trade in that session is at its last close before it.
- ``split``: the days held no longer agree with the price at the check (the close kept that day,
  or the day's own range when there is none), or a split, a bonus or a long break lies between the
  two: the two prices are not of the same share, and no move is made up from them.
- ``no_days``: no past days are kept for the instrument (a future, an option, one Upstox has
  no days of).
- The index's level at the entry is the one the run noted (``entry.bench``); for a screen that
  checks after the close, NIFTY 50's close that day. Its level at the end is its close of the same
  session.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np

from . import basis
from .rows import Read

#: The horizons in sessions, and the key each has among the report's.
SESSIONS = (1, 2, 3, 5)
KEYS = tuple(f"s{n}" for n in SESSIONS)
SPLIT, NO_DAYS = "split", "no_days"
PENDING, NO_PRICE = "pending", "no_price"
#: NIFTY 50, the index every entry is measured against, as Upstox names it.
INDEX_KEY = "NSE_INDEX|Nifty 50"
#: A price this far outside its own day's range (percent) is on another footing.
OUTSIDE = 2


class Closes(NamedTuple):
    """One instrument's closed days: what the exits read of the book."""

    read: Read
    sessions: list[int]
    high: list[int]
    low: list[int]
    close: list[int]

    @classmethod
    def of(cls, held: Any, since: int) -> Closes:
        """The days from the session ``since`` on of a book's ``Held``."""
        first = int(np.searchsorted(held.session, since))
        columns = (held.session, held.h, held.low, held.c)
        return cls(held.read, *(column[first:].tolist() for column in columns))

    def at(self, session: int) -> int | None:
        """The place of the last day on or before ``session``."""
        found = bisect_right(self.sessions, session) - 1
        return found if found >= 0 else None


def _agrees(entry: Mapping[str, Any], own: Closes, place: int) -> bool:
    """Whether the entry's price and its day in ``own`` are of the same share."""
    price, close = entry["price"], own.close[place]
    kept = price if entry["tf"] == "after_close" else _kept_close(entry)
    if kept is not None:
        return basis.same_close(kept, close)
    low, high = own.low[place], own.high[place]
    return low * (100 - OUTSIDE) <= price * 100 <= high * (100 + OUTSIDE)


def _kept_close(entry: Mapping[str, Any]) -> int | None:
    """The day's close as the screener's own prices had it, when it was measured."""
    return ((entry.get("exits") or {}).get("close") or {}).get("p")


def exits(entry: Mapping[str, Any], own: Closes | None, index: Closes) -> dict[str, dict[str, Any]]:
    """Each session horizon's exit: ``{"p": paise, "at": session, "b": the index then}``, or
    ``{"why": reason}`` (the module notes)."""
    price, session = entry.get("price"), entry["session"]
    if not isinstance(price, int) or isinstance(price, bool) or price <= 0:
        return _all(NO_PRICE)
    place = own.at(session) if own is not None else None
    if own is None or place is None or own.sessions[place] != session:
        return _all(PENDING if own is not None and own.read.complete_to < session else NO_DAYS)
    same = _agrees(entry, own, place)
    after = index.sessions[bisect_right(index.sessions, session) :]
    return {key: _one(own, index, after, n, session, same)
            for key, n in zip(KEYS, SESSIONS, strict=True)}  # fmt: skip


def _one(own: Closes, index: Closes, after: Sequence[int], n: int, session: int, same: bool):
    if len(after) < n or own.read.complete_to < after[n - 1]:
        return {"why": PENDING}
    at = after[n - 1]
    since = own.read.usable_from
    if not same or (since is not None and session < since <= at):
        return {"why": SPLIT}
    return {"p": own.close[own.at(at)], "at": at, "b": index.close[index.at(at)]}


def _all(why: str) -> dict[str, dict[str, Any]]:
    return {key: {"why": why} for key in KEYS}


def bench_of(entry: Mapping[str, Any], index: Closes) -> int | None:
    """The index's level at the entry: the run's note, or its close that day for a screen that
    checks after the close."""
    if entry["tf"] != "after_close":
        return entry.get("bench")
    place = index.at(entry["session"])
    if place is None or index.sessions[place] != entry["session"]:
        return None
    return index.close[place]


def with_sessions(
    entries: Sequence[Mapping[str, Any]], held: Mapping[str, Any], since: int
) -> list[dict[str, Any]]:
    """The entries with the session horizons beside their own exits, and the index's level;
    ``held`` is each instrument's days from the book (none: not kept), the index's among them."""
    index_held = held.get(INDEX_KEY)
    if index_held is None:
        return [{**e, "exits": {**(e.get("exits") or {}), **_all(PENDING)}} for e in entries]
    index, own = Closes.of(index_held, since), {}
    out = []
    for entry in entries:
        key = entry["key"]
        if key not in own:
            own[key] = Closes.of(held[key], since) if held.get(key) is not None else None
        found = exits(entry, own[key], index)
        bench = bench_of(entry, index)
        out.append({**entry, "exits": {**(entry.get("exits") or {}), **found}, "bench": bench})
    return out


__all__ = [
    "INDEX_KEY", "KEYS", "NO_DAYS", "SESSIONS", "SPLIT", "Closes", "bench_of", "exits",
    "with_sessions",
]  # fmt: skip
