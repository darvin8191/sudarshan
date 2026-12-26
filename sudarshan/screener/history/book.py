"""The days before today, in memory: what a run reads them from, never the store.

One ``Held`` an instrument: its read (rows.Read) and its days as arrays, about 40 KB; at most
``KEEP_SESSIONS`` days for the instruments the reader keeps. ``join`` puts them in front of today's
own candle for one instrument at one run, or says in a ``Why`` (PAST_DAYS) what keeps them from
being used. It does no I/O and takes some tens of microseconds, so a run's slice of 25
instruments stays far under the 50 ms the loop may be held.

What a run is refused, each for this instrument alone:

    unread    its days have not been read yet, or not since it joined
    none      Upstox has no past days of it
    kind      a future or an option: no past days are kept for one
    limit     past the instruments past days are kept for
    behind    the last sessions are missing: the days end before yesterday
    moved     the exchange's previous close today and the last stored close do not match:
              nothing before today is compared with it. Why they differ is not known here (a
              split, a bonus, rights, or only two closes of one day that differ); it ends with
              the day, and settle.py says what the evening's answer makes of it
    opened    today's open is far from the last stored close (under 72% or over 140% of it)
    listed    a split, a bonus or rights is listed for today, and today's prices do not show yet
              that the stored days were read after it
    apart     nothing on today's footing is left before today
    long_ago  its last day is weeks ago
    volume    (figures.other_shares, for one line) a volume it reads counts the shares of before
              a split, while the prices beside it were adjusted

A past day starts at 09:15 and ends at 15:30 of its date, whatever hours it had, so the same day of
a share and of the index are the same candle.

Beside the days it holds the 15-minute candles of the last ``m15.KEEP_SESSIONS`` sessions (about 60
KB an instrument). ``lacking`` names the sessions whose candles are not there or no longer stand on
their day candle's footing; ``m15`` puts the ones after the last of those in front of today's own
candles of 15, 30, 60, 120 or 240 minutes. What refuses the days refuses them too, and besides:

    unread15  none of its 15-minute candles have been read yet
    behind15  the last session's are missing: they end before yesterday
    unseen    (live.unseen_candle) a whole candle of today is missing: it was first followed during
              the day, or the prices paused; what came before is no longer next to today's candles
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import numpy as np

from sudarshan.alerts.market.sessions import key_day
from sudarshan.autologin.schedule import IST
from sudarshan.screener.types import DAY, OLD_SHARES, PAST_DAYS, Series, Why

from . import basis, figures, m15
from .days import KEEP_SESSIONS, Day
from .rows import EMPTY, REFUSED, Read

#: A past day's candle runs from 09:15 to 15:30 IST (minutes of the day).
OPEN_MIN, CLOSE_MIN = 9 * 60 + 15, 15 * 60 + 30
#: Segments past days are kept for.
SEGMENTS = frozenset({"NSE_EQ", "BSE_EQ", "NSE_INDEX", "BSE_INDEX"})
#: Corporate actions after which yesterday's price is another share's.
FOOTING_KINDS = frozenset({"split", "bonus", "rights"})
#: On such a day an open this near the stored close (percent) stands on the same footing: the
#: smallest bonus moves the price 4.8%.
OPEN_NEAR = 4

UNREAD, NONE, KIND, LIMIT = "unread", "none", "kind", "limit"
BEHIND, MOVED, APART, LONG_AGO, VOLUME = "behind", "moved", "apart", "long_ago", "volume"
OPENED, LISTED = "opened", "listed"
UNREAD_15, BEHIND_15, UNSEEN = "unread15", "behind15", "unseen"


class Joined(NamedTuple):
    """An instrument's candles with the days before today in front."""

    days: Series
    weeks: Series
    #: (high, low) of the 52 weeks before today, or why they are not known.
    year: tuple[int, int] | Why


class Today(NamedTuple):
    """What the run knows of today, for one instrument."""

    session: int
    #: The session before it (0: not known).
    previous: int
    boundary: int
    #: When the last session of this week ends (epoch ms).
    week_end: int
    #: The exchange's previous close and today's open, in paise, when known.
    cp: int | None = None
    opened: int | None = None
    #: The corporate actions listed for it, (kind, ex-date).
    events: Sequence[tuple[str, int]] = ()


class Held:
    """One instrument's read and days."""

    __slots__ = ("c", "flags", "h", "low", "o", "read", "session", "start", "v", "week")

    def __init__(self, read: Read, days: Sequence[Day], clock: Clock):
        self.read = read
        table = np.array(days, dtype=np.int64).reshape(-1, len(Day._fields)).T
        self.session, self.o, self.h, self.low, self.c, self.v = table
        self.start = np.array([clock.start(s) for s in self.session.tolist()], dtype=np.int64)
        self.week = np.array([clock.monday(s) for s in self.session.tolist()], dtype=np.int64)
        self._mark()

    def _mark(self) -> None:
        old = self.read.old_shares_to
        self.flags = np.where(self.session <= (old or 0), OLD_SHARES, 0).astype(np.int64)

    def with_read(self, read: Read) -> Held:
        """The same days under a new read; this one stays as it is for whoever reads it."""
        made = object.__new__(Held)
        for name in Held.__slots__:
            setattr(made, name, getattr(self, name))
        made.read = read
        made._mark()
        return made

    def bounds(self, session: int) -> tuple[int, int]:
        """The days that may be used before ``session``: [first, after)."""
        after = int(np.searchsorted(self.session, session))
        since = self.read.usable_from
        first = int(np.searchsorted(self.session, since)) if since else 0
        return min(first, after), after


class Clock:
    """The start and the Monday of a session, each worked out once."""

    def __init__(self):
        self._starts: dict[int, int] = {}
        self._mondays: dict[int, int] = {}

    def span(self, session: int) -> tuple[int, int]:
        """The start and the end of a session, as its day candle has them."""
        start = self.start(session)
        return start, start + (CLOSE_MIN - OPEN_MIN) * 60_000

    def start(self, session: int) -> int:
        found = self._starts.get(session)
        if found is None:
            day = key_day(session)
            opens = datetime(day.year, day.month, day.day, tzinfo=IST) + timedelta(minutes=OPEN_MIN)
            found = self._starts[session] = int(opens.timestamp()) * 1000
        return found

    def monday(self, session: int) -> int:
        found = self._mondays.get(session)
        if found is None:
            found = self._mondays[session] = figures.monday(session)
        return found


class Book:
    """Every instrument's days, by key. The reader fills it; the runs read it."""

    def __init__(self):
        #: Whether past days are switched on: off, nothing here is asked.
        self.on = False
        self._held: dict[str, Held] = {}
        self._reads: dict[str, Read] = {}
        self._over: frozenset[str] = frozenset()
        self._limit = 0
        self._clock = Clock()
        #: The session each instrument's price was last seen on another footing in, and how
        #: (MOVED, OPENED, LISTED).
        self._moved: dict[str, tuple[int, str]] = {}
        #: ... with the exchange's previous close that day (None: not seen), for the reader to
        #: keep: it takes each note once.
        self.notes: dict[str, tuple[int, int | None]] = {}
        #: The 15-minute candles of earlier days, and the last session of each instrument whose
        #: volumes there count the shares of before a split.
        self._m15: dict[str, m15.Sessions] = {}
        self._m15_shares: dict[str, int] = {}
        #: What ``lacking`` found, for the days and the candles it was found on.
        self._lacking: dict[str, tuple[Held, m15.Sessions | None, list[int]]] = {}

    def __len__(self) -> int:
        return len(self._held)

    def put(self, read: Read, days: Sequence[Day] | None = None) -> None:
        """An instrument's read, and its days when they changed."""
        self._reads[read.key] = read
        held = self._held.get(read.key)
        if days is not None:
            self._held[read.key] = Held(read, days, self._clock)
        elif held is not None:
            self._held[read.key] = held.with_read(read)

    def drop(self, keys: Iterable[str]) -> None:
        for key in keys:
            self._held.pop(key, None)
            self._reads.pop(key, None)
            self._moved.pop(key, None)
            self.notes.pop(key, None)
            self._m15.pop(key, None)
            self._m15_shares.pop(key, None)
            self._lacking.pop(key, None)

    def clear(self) -> None:
        self._held, self._reads, self._over = {}, {}, frozenset()
        self._moved, self.notes = {}, {}
        self._m15, self._m15_shares, self._lacking = {}, {}, {}

    def over(self, keys: Iterable[str], limit: int) -> None:
        """The instruments left out by the reader's ``limit``."""
        self._over, self._limit = frozenset(keys), limit

    @property
    def left_out(self) -> int:
        return len(self._over)

    def reads(self) -> Mapping[str, Read]:
        return self._reads

    def held(self, keys: Iterable[str]) -> dict[str, Held]:
        """The instruments' days as they stand: a later read puts new ones in their place, so
        another thread may go on reading these (the After entry answer)."""
        return {key: self._held[key] for key in keys if key in self._held}

    def closes_of(self, session: int, before: int) -> dict[str, int]:
        """The stored close of ``session``, the last one before the day ``before``, of every
        instrument whose days reach it."""
        out = {}
        for key, held in self._held.items():
            first, after = held.bounds(before)
            if first < after and int(held.session[after - 1]) == session:
                out[key] = int(held.c[after - 1])
        return out

    def sessions(self, key: str) -> list[int]:
        """The sessions held of one instrument, oldest first."""
        held = self._held.get(key)
        return [] if held is None else held.session.tolist()

    # ---- the 15-minute candles of earlier days ---------------------------------------------------
    def put_m15(self, key: str, sessions: Mapping[int, np.ndarray], since: int) -> None:
        """Sessions of candles (``m15.unpack``) beside the ones held, in place of the same ones;
        those before ``since`` go."""
        own = self._m15.get(key)
        parts = {**(own.parts() if own is not None else {}), **sessions}
        kept = sorted((s, columns) for s, columns in parts.items() if s >= since)
        self._m15[key] = m15.Sessions(kept, self._clock.span)

    def old_shares_m15(self, key: str, session: int) -> None:
        self._m15_shares[key] = session

    def held_m15(self, key: str, sessions: Iterable[int]) -> dict[int, Day]:
        """The named sessions of candles, each as one day candle, where any are held."""
        own = self._m15.get(key)
        found = {} if own is None else {session: own.day(session) for session in sessions}
        return {session: day for session, day in found.items() if day is not None}

    def days_of(self, key: str, sessions: Iterable[int]) -> dict[int, Day]:
        """The day candles of the named sessions."""
        held, out = self._held[key], {}
        for session in sessions:
            at = int(np.searchsorted(held.session, session))
            if at < len(held.session) and int(held.session[at]) == session:
                out[session] = _day_at(held, at)
        return out

    def _window(self, held: Held) -> int:
        """The place of the first day 15-minute candles are kept for."""
        since = held.read.usable_from
        first = int(np.searchsorted(held.session, since)) if since else 0
        return max(first, len(held.session) - m15.KEEP_SESSIONS)

    def window_m15(self, key: str) -> int:
        """The first session 15-minute candles are kept for (0: no day is held)."""
        held = self._held.get(key)
        return (
            int(held.session[self._window(held)]) if held is not None and len(held.session) else 0
        )

    def lacking(self, key: str) -> list[int]:
        """The sessions of the last ``m15.KEEP_SESSIONS`` whose 15-minute candles are not held, or
        are not on their day candle's footing, oldest first."""
        held, own = self._held.get(key), self._m15.get(key)
        if held is None or not len(held.session):
            return []
        known = self._lacking.get(key)
        if known is not None and known[0] is held and known[1] is own:
            return known[2]
        span = slice(self._window(held), None)
        sessions = held.session[span]
        if own is None:
            found = sessions.tolist()
        else:
            days = np.column_stack((held.h[span], held.low[span], held.c[span]))
            found = sessions[own.missing(sessions, days)].tolist()
        self._lacking[key] = (held, own, found)
        return found

    def quarters_m15(self, key: str, session: int) -> frozenset[int]:
        """The quarter hours an instrument has a candle in on a session; none: it is not held."""
        own = self._m15.get(key)
        return own.quarters(session) if own is not None else frozenset()

    def old_shares(self, key: str) -> int:
        """The last session whose volumes, by the day or by the quarter hour, still count the shares
        of before a split (0: none)."""
        held = self._held.get(key)
        days = held.read.old_shares_to if held is not None else None
        return max(self._m15_shares.get(key, 0), days or 0)

    def usable_m15(self, key: str) -> int:
        """How many sessions of candles stand together up to the last one read: the latest day may
        still be missing in the evening."""
        held, own = self._held.get(key), self._m15.get(key)
        if held is None or own is None or not len(held.session):
            return 0
        lacking = [s for s in self.lacking(key) if s != int(held.session[-1])]
        after = lacking[-1] if lacking else self.window_m15(key) - 1
        first, end = own.bounds(after, int(held.session[-1]) + 1)
        return end - first

    def m15(self, key: str, tf: int, today: Series, now: Today, most: int) -> Series | Why:
        """The instrument's candles of ``tf`` minutes (``m15.TFS``) with those of earlier days in
        front of today's, at most ``most``, or why they cannot be used."""
        held = self._usable(key, now)
        if isinstance(held, Why):
            return held
        own = self._m15.get(key)
        if own is None or not len(own):
            return Why(PAST_DAYS, (UNREAD_15,))
        lacking = self.lacking(key)
        at = bisect_left(lacking, now.session)
        after = lacking[at - 1] if at else self.window_m15(key) - 1
        first, end = own.bounds(after, now.session)
        if first == end:
            ended = int(np.searchsorted(own.sessions, after))
            if not ended:
                return Why(PAST_DAYS, (UNREAD_15,))
            return Why(PAST_DAYS, (BEHIND_15, int(own.sessions[ended - 1])))
        return own.in_front(tf, first, end, today, most, self.old_shares(key))

    # ---- a run ---------------------------------------------------------------------------------
    def join(self, key: str, today: Series, now: Today) -> Joined | Why:
        """The instrument's day and week candles up to today's, ``today`` being today's own day
        candle (none when it has not traded), or why its past days cannot be used."""
        held = self._usable(key, now)
        if isinstance(held, Why):
            return held
        first, after = held.bounds(now.session)
        days = _joined(held, first, after, today)
        this_week = self._clock.monday(now.session)
        week = np.append(held.week[first:after], [this_week] * len(today))
        # a last week that is this one ends with this week's last session; another is over
        ends = now.week_end if int(week[-1]) == this_week else 0
        weeks = figures.weeks(days, week, now.boundary, ends)
        return Joined(days, weeks, figures.year_before(days, now.session))

    def _usable(self, key: str, now: Today) -> Held | Why:
        if key.partition("|")[0] not in SEGMENTS:
            return Why(PAST_DAYS, (KIND,))
        held, read = self._held.get(key), self._reads.get(key)
        if held is None or not len(held.session):
            if key in self._over:
                return Why(PAST_DAYS, (LIMIT, self._limit))
            gone = read is not None and read.state in (REFUSED, EMPTY)
            return Why(PAST_DAYS, (NONE if gone else UNREAD,))
        if held.read.complete_to < now.previous:
            return Why(PAST_DAYS, (BEHIND, int(held.session[-1])))
        first, after = held.bounds(now.session)
        if first == after:
            return Why(PAST_DAYS, (APART, held.read.usable_from or 0))
        last = int(held.session[after - 1])
        if (key_day(now.session) - key_day(last)).days > basis.HOLE_DAYS:
            return Why(PAST_DAYS, (LONG_AGO, last))
        how = self._on_other_footing(key, int(held.c[after - 1]), now)
        return held if how is None else Why(PAST_DAYS, (how,))

    def _on_other_footing(self, key: str, close: int, now: Today) -> str | None:
        """MOVED, OPENED or LISTED when today's price cannot be held against the stored days; it stays so
        for the rest of the session, and is over with it."""
        if key.partition("|")[0].endswith("_INDEX"):
            return None
        session, how = self._moved.get(key, (0, None))
        if session == now.session:
            return how
        if basis.moved_today(close, now.cp, None):
            how = MOVED
        elif basis.moved_today(close, None, now.opened):
            how = OPENED
        elif self._changed(close, now):
            how = LISTED
        else:
            return None
        self._moved[key], self.notes[key] = (now.session, how), (now.session, now.cp)
        return how

    @staticmethod
    def _changed(close: int, now: Today) -> bool:
        """A split, a bonus or rights listed for today: the stored days are used only when both
        the exchange's previous close and today's open say they were read after the change."""
        if not any(
            k in FOOTING_KINDS and now.previous < day <= now.session for k, day in now.events
        ):
            return False
        return not (now.cp and now.opened and basis.same_close(close, now.opened, OPEN_NEAR))


def _day_at(held: Held, at: int) -> Day:
    return Day(
        int(held.session[at]), int(held.o[at]), int(held.h[at]), int(held.low[at]),
        int(held.c[at]), int(held.v[at]),
    )  # fmt: skip


def _joined(held: Held, first: int, after: int, today: Series) -> Series:
    span = slice(first, after)
    start, size = held.start[span], after - first
    minutes = (CLOSE_MIN - OPEN_MIN) * 60_000
    columns = [
        np.concatenate(pair)
        for pair in (
            (start, today.start), (start + minutes, today.end),
            (held.session[span], today.session), (held.o[span], today.o), (held.h[span], today.h),
            (held.low[span], today.l), (held.c[span], today.c), (held.v[span], today.v),
            (np.full(size, -1, dtype=np.int64), today.oi),
            (np.zeros(size, dtype=np.int64), today.atp), (held.flags[span], today.flags),
        )
    ]  # fmt: skip
    for column in columns:
        column.flags.writeable = False
    return Series(DAY, *columns, forming=today.forming)


def facts(reads: Mapping[str, Read], wanted: Sequence[Any], target: int) -> dict[str, int]:
    """How many of the instruments wanted are complete up to ``target``, and how the others
    stand (/health)."""
    out = {"wanted": len(wanted), "ready": 0, "waiting": 0, "failed": 0, "none": 0, "to_read": 0}
    for want in wanted:
        read = reads.get(want.key)
        if read is not None and target and read.complete_to >= target:
            out["ready"] += 1
        else:
            state = "to_read" if read is None else read.state
            out[{"ok": "to_read", "refused": "none", "empty": "none"}.get(state, state)] += 1
    return out


__all__ = [
    "APART", "BEHIND", "BEHIND_15", "KEEP_SESSIONS", "KIND", "LIMIT", "LISTED", "LONG_AGO", "MOVED",
    "NONE", "OPENED", "UNREAD", "UNREAD_15", "UNSEEN", "VOLUME",
    "Book", "Joined", "Today", "facts",
]  # fmt: skip
