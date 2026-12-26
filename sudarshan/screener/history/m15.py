"""The 15-minute candles of earlier days (M9.1 D4): Upstox's answer as sessions of candles, whether a
session stands on its day candle's footing, how it is packed, and the candles of 15, 30, 60, 120
and 240 minutes made from it. Pure.

    GET /v3/historical-candle/{key}/minutes/15/{to}/{from}
      -> {"status": "success", "data": {"candles": [[time, open, high, low, close, volume, oi], ...]}}

newest first, the time each candle's start in IST ("2026-12-22T15:15:00+05:30"). The page is Upstox's
"Historical Candle Data V3" (v3/get-historical-candle-data); that sizes of 1 to 15 minutes give a
month a request at most is upstream's own table (broker/upstox/api/data.py, ``chunk_limits``).

- One row that cannot be read refuses the whole answer, as for the day candles (days.py).
- A candle belongs to the session's own quarter hours, counted from its open (09:15). What comes
  before the open is no candle of it; what starts at the close or within the quarter after it (the
  closing auction's price) belongs to the day's last candle, as in today's own bars; anything later
  (the post-close session) is left out.
- A session is used only while it stands on the footing of the day candle of the same session, which
  basis.py keeps on today's: two of its high, low and close must be the day's (``agrees``). After a
  split or a bonus the day candles change first, so the candles read before it stop agreeing, are
  not used, and are asked for again.
- An index, or a share with derivatives, has a candle in every quarter hour of the session but the
  last; one without is a part of it (``whole``). In a quarter hour the leading index has none of
  either, the exchange stood still.
- Another share may not trade for an hour. It lost a part of the session when quarter hours are
  missing and the others hold clearly less than the day's volume (``short``).
"""

from __future__ import annotations

import zlib
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import datetime
from typing import NamedTuple

import numpy as np

from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import day_key
from sudarshan.autologin.schedule import IST
from sudarshan.screener.types import OLD_SHARES, Series

from .basis import TOLERANCE, same_close
from .days import VOLUME_MAX, Day, Unusable

SIZE = 15
SIZE_MS = SIZE * 60_000
#: The candles that can be made from quarter hours: they too start at the session's open.
TFS = (15, 30, 60, 120, 240)
#: Sessions kept an instrument: an EMA of 200 candles of 60 minutes is ready after 600 of them, 86
#: sessions of 7.
KEEP_SESSIONS = 90
#: Calendar days asked for at once: under a month, whichever month it is.
CHUNK_DAYS = 28
#: Under this much of the day's volume, in percent, a session with quarter hours missing has a hole:
#: the pre-open's trades, which may be in the day and in no candle, stay well inside the rest.
VOLUME_PCT = 80
#: More rows than two months of quarter hours is no answer to anything asked here.
ROWS_MAX = 2_000
PRICE_MAX = (1 << 31) - 1
#: How a candle is packed: its quarter hour, its prices, its volume.
_ROW = 1 + 4 * 4 + 8


class Quarter(NamedTuple):
    """One candle: the quarter hour of its session (0 from the open), prices in paise."""

    k: int
    o: int
    h: int
    low: int
    c: int
    v: int


class Hours(NamedTuple):
    """A session's hours, in IST minutes of the day."""

    opens: int
    closes: int

    @property
    def last(self) -> int:
        """The quarter hour of the day's last candle."""
        return (self.closes - self.opens - 1) // SIZE


def _start(raw) -> datetime:
    try:
        at = datetime.fromisoformat(raw)
    except (TypeError, ValueError):
        raise Unusable("a candle has no time") from None
    return at.replace(tzinfo=IST) if at.tzinfo is None else at.astimezone(IST)


def _quarter(minute: int, hours: Hours) -> int | None:
    """The quarter hour a candle that starts at ``minute`` belongs to; None: none of the session."""
    if minute + SIZE <= hours.opens or minute >= hours.closes + SIZE:
        return None
    return min(max(minute - hours.opens, 0) // SIZE, hours.last)


def _row(row, index: bool) -> tuple[datetime, list[int], int] | None:
    if not isinstance(row, list | tuple) or len(row) < 6:
        raise Unusable("a candle is cut off")
    volume = row[5]
    if isinstance(volume, bool) or not isinstance(volume, int | float):
        raise Unusable("a candle has no volume")
    if not 0 <= volume < VOLUME_MAX:
        raise Unusable("a candle has no volume")
    at = _start(row[0])
    if not index and volume == 0:
        return None  # nothing traded: no candle, as on a chart
    prices = [paise(value) for value in row[1:5]]
    if any(price is None or not 0 < price <= PRICE_MAX for price in prices):
        raise Unusable("a candle has no price")
    return at, prices, round(volume)


def read(
    payload, *, index: bool, last: int, hours_of: Callable[[int], Hours | None]
) -> dict[int, tuple[Quarter, ...]]:
    """The answer's candles by session up to the session ``last``, each session's oldest first;
    ``Unusable`` when a row cannot be read. ``hours_of``: a session's hours, None when it has none."""
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("candles") if isinstance(data, dict) else None
    if not isinstance(rows, list) or payload.get("status") != "success":
        raise Unusable("the answer holds no candles")
    if len(rows) > ROWS_MAX:
        raise Unusable("the answer holds more candles than were asked for")
    found: dict[int, dict[datetime, tuple]] = {}
    for raw in rows:
        got = _row(raw, index)
        if got is None:
            continue
        at, prices, volume = got
        candle = (prices[0], max(prices), min(prices), prices[3], volume)
        held = found.setdefault(day_key(at.date()), {})
        if held.setdefault(at, candle) != candle:
            raise Unusable("a candle is given twice, differently")
    return {
        session: made
        for session, candles in sorted(found.items())
        if session <= last and (made := _session(candles, hours_of(session)))
    }


def _session(candles: Mapping[datetime, tuple], hours: Hours | None) -> tuple[Quarter, ...]:
    if hours is None:
        return ()
    out: list[Quarter] = []
    for at in sorted(candles):
        k = _quarter(at.hour * 60 + at.minute, hours)
        if k is None:
            continue
        o, h, low, c, v = candles[at]
        if out and out[-1].k == k:
            was = out[-1]
            out[-1] = Quarter(k, was.o, max(was.h, h), min(was.low, low), c, was.v + v)
        else:
            out.append(Quarter(k, o, h, low, c, v))
    return tuple(out)


# ---- a session against its day candle ----------------------------------------------------------------
def as_day(session: int, rows: Sequence[Quarter]) -> Day:
    """The session's candles as one day candle."""
    return Day(
        session, rows[0].o, max(r.h for r in rows), min(r.low for r in rows), rows[-1].c,
        sum(r.v for r in rows),
    )  # fmt: skip


def agrees(own: Day, day: Day) -> bool:
    """Whether a session's candles and its day candle are on one footing. The day's close may be the
    exchange's official one, and its high or low the opening or closing auction's, so one of the
    three may differ by more than the tolerance; the smallest bonus moves all three."""
    pairs = ((own.h, day.h), (own.low, day.low), (own.c, day.c))
    return sum(same_close(a, b) for a, b in pairs) >= 2


def ends(rows: Sequence[Quarter], hours: Hours) -> bool:
    """Whether the session's first quarter hour is there, and its last or the one before (the last
    holds only the closing auction's price until December 2026)."""
    return bool(rows) and rows[0].k == 0 and rows[-1].k >= hours.last - 1


def whole(rows: Sequence[Quarter], hours: Hours, needed: Collection[int] | None = None) -> bool:
    """Whether an index, or a share with derivatives, has all of the session: every quarter hour but
    the last. ``needed``: the quarter hours the leading index has of it, when it has the session."""
    have = {row.k for row in rows}
    asked = range(hours.last) if needed is None else needed
    return bool(have) and all(k in have for k in asked if k < hours.last)


def short(rows: Sequence[Quarter], day: Day, hours: Hours) -> bool:
    """Whether another share lost a part of the session: see the module notes."""
    have = {row.k for row in rows if row.k < hours.last}
    return len(have) < hours.last and sum(row.v for row in rows) * 100 < day.v * VOLUME_PCT


# ---- packed, as screener.db keeps it ------------------------------------------------------------------
def pack(rows: Sequence[Quarter]) -> bytes:
    """A session's candles, about 400 bytes; none at all: a session Upstox has no candle of."""
    table = np.array(rows, dtype=np.int64).reshape(-1, len(Quarter._fields)).T
    raw = (
        table[0].astype("<u1").tobytes()
        + table[1:5].astype("<i4").tobytes()
        + table[5].astype("<i8").tobytes()
    )
    return zlib.compress(raw, 6)


def unpack(packed: bytes) -> np.ndarray:
    """The columns of ``Quarter`` (k, o, h, low, c, v), a row each."""
    raw = zlib.decompress(packed)
    count, rest = divmod(len(raw), _ROW)
    if rest:
        raise ValueError("a kept session of candles is not whole")
    k = np.frombuffer(raw, "<u1", count)
    prices = np.frombuffer(raw, "<i4", count * 4, offset=count).reshape(4, count)
    v = np.frombuffer(raw, "<i8", count, offset=count * 17)
    return np.vstack([k, prices, v]).astype(np.int64)


# ---- one instrument's sessions in memory ----------------------------------------------------------------
class Sessions:
    """One instrument's candles of earlier days as arrays, oldest first: about 60 KB."""

    __slots__ = (
        "c",
        "closes",
        "first",
        "h",
        "k",
        "low",
        "o",
        "opens",
        "sessions",
        "v",
        "whole_days",
    )

    def __init__(self, parts: Iterable[tuple[int, np.ndarray]], span_of: Callable[[int], tuple]):
        """``parts``: (session, its ``unpack`` columns), ascending; ``span_of``: a session's open and
        close in epoch ms."""
        held = list(parts)
        table = np.concatenate([np.empty((6, 0), dtype=np.int64), *(p for _, p in held)], axis=1)
        self.k = table[0].astype(np.uint8)
        self.o, self.h, self.low, self.c = (table[n].astype(np.int32) for n in range(1, 5))
        self.v = table[5].copy()  # a view would keep the whole table, twice the size, in memory
        self.sessions = np.array([session for session, _ in held], dtype=np.int64)
        counts = [columns.shape[1] for _, columns in held]
        #: Where each session's candles begin, and after the last one.
        self.first = np.concatenate(([0], np.cumsum(counts, dtype=np.int64))).astype(np.int64)
        spans = [span_of(session) for session, _ in held]
        self.opens = np.array([span[0] for span in spans], dtype=np.int64)
        self.closes = np.array([span[1] for span in spans], dtype=np.int64)
        #: Each session as one day candle: its open, high, low, close and volume (all 0: Upstox has
        #: no candle of it).
        self.whole_days = np.array(
            [_day_of(columns) for _, columns in held], dtype=np.int64
        ).reshape(-1, 5)

    def __len__(self) -> int:
        return len(self.sessions)

    def day(self, session: int) -> Day | None:
        """A session as one day candle; None: it is not held, or Upstox has no candle of it."""
        at = int(np.searchsorted(self.sessions, session))
        if at == len(self.sessions) or int(self.sessions[at]) != session:
            return None
        found = self.whole_days[at].tolist()
        return Day(session, *found) if found[1] else None

    def quarters(self, session: int) -> frozenset[int]:
        """The quarter hours a session has a candle in; none: it is not held."""
        at = int(np.searchsorted(self.sessions, session))
        if at == len(self.sessions) or int(self.sessions[at]) != session:
            return frozenset()
        return frozenset(self.k[int(self.first[at]) : int(self.first[at + 1])].tolist())

    def missing(self, sessions: np.ndarray, days: np.ndarray) -> np.ndarray:
        """Which of ``sessions`` (ascending) are not held, or are held on another footing than their
        day candles ``days`` (a row each: high, low, close): ``agrees``, all at once."""
        if not len(self.sessions):
            return np.ones(len(sessions), dtype=bool)
        at = np.minimum(np.searchsorted(self.sessions, sessions), len(self.sessions) - 1)
        own = self.whole_days[at][:, 1:4]
        near = np.abs(own - days) * 100 <= TOLERANCE * np.maximum(own, days)
        fits = (near.sum(axis=1) >= 2) | (own[:, 0] == 0)
        return ~((self.sessions[at] == sessions) & fits)

    def parts(self) -> dict[int, np.ndarray]:
        """Each session's columns again, for a set made with others in their place."""
        table = np.vstack([self.k, self.o, self.h, self.low, self.c, self.v]).astype(np.int64)
        edges = self.first.tolist()
        return {
            session: table[:, edges[at] : edges[at + 1]]
            for at, session in enumerate(self.sessions.tolist())
        }

    def bounds(self, after: int, before: int) -> tuple[int, int]:
        """The sessions after ``after`` and before ``before``: [first, end)."""
        first = int(np.searchsorted(self.sessions, after, side="right"))
        end = int(np.searchsorted(self.sessions, before, side="left"))
        return min(first, end), end

    def in_front(
        self, tf: int, first: int, end: int, today: Series, most: int, old_shares_to: int
    ) -> Series:
        """The candles of ``tf`` minutes of the sessions [first, end), today's after them, at most
        ``most`` of them. ``old_shares_to``: the last session whose volume counts the shares of
        before a split (0: none)."""
        a, b = int(self.first[first]), int(self.first[end])
        counts = np.diff(self.first[first : end + 1])
        at = np.repeat(np.arange(first, end), counts)  # each candle's session
        group = self.k[a:b].astype(np.int64) // (tf // SIZE)
        lead = np.flatnonzero(np.diff(at, prepend=-1) | np.diff(group, prepend=-1))
        keep = max(most - len(today), 0)
        lead = lead[max(len(lead) - keep, 0) :] if keep else lead[:0]
        if not len(lead):
            return today
        base = int(lead[0])
        a, at, group, lead = a + base, at[base:], group[base:], lead - base
        tail = np.append(lead[1:], b - a) - 1
        of = at[lead]
        start = self.opens[of] + group[lead] * (tf * 60_000)
        session = self.sessions[of]
        columns = (
            start, np.minimum(start + tf * 60_000, self.closes[of]), session,
            self.o[a:b][lead], np.maximum.reduceat(self.h[a:b], lead),
            np.minimum.reduceat(self.low[a:b], lead), self.c[a:b][tail],
            np.add.reduceat(self.v[a:b], lead),
            np.full(len(lead), -1, dtype=np.int64), np.zeros(len(lead), dtype=np.int64),
            np.where(session <= old_shares_to, OLD_SHARES, 0),
        )  # fmt: skip
        now = (today.start, today.end, today.session, today.o, today.h, today.l, today.c, today.v,
               today.oi, today.atp, today.flags)  # fmt: skip
        joined = [np.concatenate(pair).astype(np.int64) for pair in zip(columns, now, strict=True)]
        for column in joined:
            column.flags.writeable = False
        return Series(tf, *joined, forming=today.forming)


def _day_of(columns: np.ndarray) -> tuple[int, int, int, int, int]:
    if not columns.shape[1]:
        return (0, 0, 0, 0, 0)
    return (
        int(columns[1, 0]), int(columns[2].max()), int(columns[3].min()), int(columns[4, -1]),
        int(columns[5].sum()),
    )  # fmt: skip


__all__ = [
    "CHUNK_DAYS", "KEEP_SESSIONS", "SIZE", "TFS", "Hours", "Quarter", "Sessions", "agrees", "as_day",
    "ends", "pack", "read", "short", "unpack", "whole",
]  # fmt: skip
