"""The candles before the one now (M10.2 types 3 and 2b): what no tick carries. Pure.

An indicator needs the closes of hundreds of closed candles, and a break of the previous day's high
that day's candle. Both come from OpenAlgo's own history, read by the runtime (warmup.py) and
handed to the Book's ``Past`` here; from then on the ticks the Book already gets make today's
candles, so nothing is read again on a timer.

``read_of`` turns the history's rows into a ``Read``, on the engine's own grid (clock.candle: from
the session's start, the last candle ending with the session):

- closed candles only. The one still forming when the read was asked gives its last price, which
  counts until a trade is seen;
- a row before a session's start (the pre-open) is left out. One at or after its end is the closing
  auction's or an index's closing value: it closes that day's last candle, as the engine closes
  today's (sessions.py);
- a candle in which nothing traded does not exist, as on a chart (not told apart for an index,
  which has no volume);
- a read that cannot be whole is refused (``Unreadable``), never patched: no candle of the session
  before, or candles that do not start where the market's do.

A stock's run starts again after a hole of more than HOLE_DAYS (it was suspended) or a jump of more
than JUMP between two sessions (a split or a bonus the history was not adjusted for): figures from
before it would be another price's.

``Past`` answers ``closes``: every close before a candle, those of the read and then those the
ticks made. A pause in checking that ended after the read may have hidden trades, so the read stops
counting (``stamp`` is None) until the runtime has read again.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import NamedTuple

from sudarshan.alerts.market.clock import GAP_MS, Market, candle, within
from sudarshan.alerts.market.grain import paise, per_rupee
from sudarshan.alerts.market.sessions import (
    AUCTION_SEGMENTS,
    INDEX_SEGMENTS,
    Session,
    epoch_ms,
    key_day,
    session,
)
from sudarshan.autologin.schedule import IST

#: Closed candles kept from a read: enough for the longest indicator (indicators.py).
KEEP = 1000
#: Candles of a size in the shortest session (cash, 6 h 15 min): how far back a read must ask.
A_DAY = {5: 75, 15: 25, 60: 7, 0: 1}
#: A first candle this many days after the day asked from means the instrument has none earlier.
SHORT_DAYS = 10
#: No NSE or BSE holiday run is this long: a longer hole is a suspension or a lost part.
HOLE_DAYS = 10
#: A close more than this times, or under this part of, the next session's first (35%).
JUMP = 1.54


class Unreadable(ValueError):
    """The rows cannot give whole candles; ``str()`` says why, in words for the journal."""


class Bar(NamedTuple):
    """One closed candle, prices in paise; ``start`` epoch ms (a day candle's: that midnight)."""

    start: int
    high: int
    low: int
    close: int


class Read(NamedTuple):
    """One instrument's closed candles of one size, as one read of the history gave them."""

    #: The session it was read for (YYYYMMDD), and when it was asked (epoch ms).
    session: int
    at: int
    #: How many closed candles were wanted.
    count: int
    #: The start of the candle forming at ``at`` (or the next to open): the ticks make it and
    #: every one after it.
    open_start: int
    #: The closed ones before it, oldest first.
    bars: tuple[Bar, ...]
    #: That candle's last price in the history, when it had one.
    forming: int | None = None
    #: The instrument has no candle earlier than the first here (listed since, or see above).
    short: bool = False
    #: The last close of the session before today.
    eve: int | None = None


class Made(NamedTuple):
    """A candle of today's as the ticks make it: its last price, and that trade's time."""

    start: int
    close: int
    at: int


def days_back(minutes: int, count: int) -> int:
    """Calendar days a read of ``count`` candles asks for: its sessions, with weekends and
    holidays (about 248 sessions a year) and a week more."""
    sessions = math.ceil(count / A_DAY[minutes]) + 1
    return math.ceil(sessions * 1.5) + 7


def read_of(
    rows,
    *,
    segment: str,
    minutes: int,
    count: int,
    today: date,
    at: int,
    previous: int,
    asked_from: date,
    window_of: Callable[[date], tuple[int, int] | None],
    session_on: Callable[[date], tuple[Session | None, bool]] | None = None,
) -> Read:
    """The history's rows ({timestamp (epoch s), high, low, close, volume}) as a ``Read`` asked at
    ``at``. ``previous`` is the trading day before today (YYYYMMDD), ``asked_from`` the first day
    asked for and ``window_of`` a day's own session window (a Muhurat evening). ``session_on`` is
    MCX's or a currency segment's day instead: (its session, whether it kept other hours).
    ``Unreadable`` when they cannot give whole candles."""
    if not isinstance(rows, list):
        raise Unreadable("OpenAlgo's history came back in an unexpected shape")

    def day_of(day: date) -> tuple[Session | None, bool]:
        if session_on is not None:
            return session_on(day)
        window = window_of(day)
        return session(segment, day, trading_day=True, window=window), window is not None

    grids: dict[date, Session] = {}
    own: dict[date, bool] = {}
    found: dict[int, Bar] = {}
    last_of: dict[date, int] = {}
    forming = None
    index, per = segment in INDEX_SEGMENTS, per_rupee(segment)
    for stamp, high, low, close in sorted(_prices(rows, index, per)):
        day = datetime.fromtimestamp(stamp / 1000, IST).date()
        if day > today or (day == today and not minutes):
            continue
        if not minutes:
            start = epoch_ms(day, 0)
        else:
            if day not in grids:
                grids[day], own[day] = day_of(day)
            grid = grids[day]
            if grid is None or stamp < grid.start:
                continue
            if stamp >= grid.end:  # the closing price: the close of that day's last candle
                start = last_of.get(day)
                if start is not None and day != today:
                    bar = found[start]
                    found[start] = Bar(start, max(bar.high, high), min(bar.low, low), close)
                continue
            _, start, end = candle(grid, minutes, stamp)
            if start != stamp:
                if not own[day] or day == today:
                    raise Unreadable("the history's candles do not start where the market's do")
                start = stamp  # an earlier special session, counted from another minute than ours
            if day == today and end > at:
                forming = close if start <= at else forming
                continue
        found[start] = Bar(start, high, low, close)
        last_of[day] = start
    bars = [found[start] for start in sorted(found)]
    before = [bar for bar in bars if _day(bar.start) < today]
    if not before:
        raise Unreadable("the history has no earlier session")
    if previous and _day(before[-1].start) < key_day(previous):
        raise Unreadable("the last session's candles are not in the history yet")
    bars, cut = _whole(bars, segment)
    grid, _ = day_of(today)
    if grid is None:
        raise Unreadable("the market has no session today")
    open_start = _open_start(grid, minutes, at)
    short = cut or (_day(bars[0].start) - asked_from).days > SHORT_DAYS
    return Read(grid.key, at, count, open_start, tuple(bars[-KEEP:]), forming, short,
                before[-1].close)  # fmt: skip


def _prices(rows, index: bool, per: int):
    """(epoch ms, high, low, close) of each row in which something traded, prices in paise."""
    for row in rows:
        stamp = row.get("timestamp") if isinstance(row, dict) else None
        if isinstance(stamp, bool) or not isinstance(stamp, int | float) or not 0 < stamp < 1e11:
            raise Unreadable("a history row has no date")
        volume = row.get("volume")
        if not index and volume == 0:  # nothing traded in it: a chart draws no candle
            continue
        prices = [paise(row.get(name), per) for name in ("high", "low", "close")]
        if None in prices:
            raise Unreadable("a history row has no price")
        yield round(stamp * 1000), *prices


def _day(start: int) -> date:
    return datetime.fromtimestamp(start / 1000, IST).date()


def _open_start(grid: Session, minutes: int, at: int) -> int:
    if at < grid.start:
        return grid.start
    if at >= grid.end:
        return grid.end
    return candle(grid, minutes, at)[1]


def _whole(bars: list[Bar], segment: str) -> tuple[list[Bar], bool]:
    """The run after its last hole or, for a stock, its last jump between two sessions, and
    whether it was cut."""
    stock, first = segment in AUCTION_SEGMENTS, 0
    for i in range(1, len(bars)):
        gap = _day(bars[i].start) - _day(bars[i - 1].start)
        if gap > timedelta(days=HOLE_DAYS):
            first = i
        elif gap and stock:
            a, b = bars[i - 1].close, bars[i].close
            if a > b * JUMP or b > a * JUMP:
                first = i
    return bars[first:], first > 0


class Past:
    """What the Book knows of the candles before now, by instrument key and candle size."""

    def __init__(self) -> None:
        self._reads: dict[tuple[str, int], Read] = {}
        #: Instrument key -> the candle sizes (minutes) its alerts need the ticks to make.
        self._sizes: dict[str, tuple[int, ...]] = {}
        self._made: dict[tuple[str, int], list[Made]] = {}

    def follow(self, key: str, sizes: frozenset[int]) -> None:
        """The candle sizes ``key``'s Active alerts need now (0, the day, is never made from
        ticks: its candle ends with the session). What is held stays until ``prune``: an edit
        takes an alert out of the Book and puts it back."""
        made = tuple(sorted(sizes - {0}))
        if made:
            self._sizes[key] = made
        else:
            self._sizes.pop(key, None)

    def prune(self, wanted: set[tuple[str, int]]) -> None:
        """Forget every (key, minutes) no Active alert needs any more."""
        for held in (self._reads, self._made):
            for gone in [k for k in held if k not in wanted]:
                del held[gone]

    def trade(self, key: str, value: int, at: int, grid: Session) -> None:
        """A trade the gate let through, at ``at`` on the cash grid (a closing print: the last
        moment of the session). One for a candle before the newest changes nothing."""
        for minutes in self._sizes.get(key, ()):
            start = candle(grid, minutes, at)[1]
            made = self._made.setdefault((key, minutes), [])
            if made and made[0].start < grid.start:  # an earlier session's
                made.clear()
            if made and made[-1].start == start:
                made[-1] = Made(start, value, at)
            elif not made or made[-1].start < start:
                made.append(Made(start, value, at))

    def give(self, key: str, minutes: int, read: Read, since: int = 0) -> None:
        """One read of the history. ``since`` is when the last pause in checking ended: a price
        the ticks gave before it is older than the read's."""
        for held in [k for k, r in self._reads.items() if r.session != read.session]:
            del self._reads[held]
        self._reads[(key, minutes)] = read
        if not minutes:
            return
        made = [m for m in self._made.get((key, minutes), ()) if m.start >= read.open_start]
        if read.forming is not None and not (
                made and made[0].start == read.open_start and made[0].at >= since):  # fmt: skip
            later = [m for m in made if m.start > read.open_start]
            made = [Made(read.open_start, read.forming, read.at), *later]
        self._made[(key, minutes)] = made

    def read(self, key: str, minutes: int) -> Read | None:
        return self._reads.get((key, minutes))

    def stamp(self, key: str, minutes: int, segment: str, market: Market) -> int | None:
        """The moment of the read that counts for today's session, or None: none yet, or a pause
        since then may have hidden trades of the candles being made."""
        read = self._reads.get((key, minutes))
        if read is None or read.session != market.today:
            return None
        if minutes and market.pauses and hidden(read.at, segment, market):
            return None
        return read.at

    def closes(self, key: str, minutes: int, start: int) -> list[int]:
        """Every close before the candle that starts at ``start``, oldest first."""
        read = self._reads[(key, minutes)]
        made = self._made.get((key, minutes), ())
        return [bar.close for bar in read.bars] + [
            m.close for m in made if read.open_start <= m.start < start]  # fmt: skip


def hidden(since: int, segment: str, market: Market) -> bool:
    """Whether a pause longer than the usual gap, inside the segment's session, reached past
    ``since`` (epoch ms)."""
    span = market.sessions.get(segment)
    if span is None:
        return False
    for pause in within(market.pauses, span.start, span.end):
        if pause.end is None:
            return True
        if pause.end > since and pause.end - pause.start > GAP_MS:
            return True
    return False
