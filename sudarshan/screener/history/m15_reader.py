"""The reader's second pass (reader.py): the 15-minute candles of earlier days.

    who      every instrument the daily candles are kept for, but India VIX and those only read by
             the day (``reader.Want.days_only``)
    when     in the same slots, once no daily candle is due: the daily candles say which sessions an
             instrument traded in, and hold each session's candles to today's footing (m15.agrees)
    what     the newest session that is missing or on another footing, and the missing ones of the 28
             days before it, in one request; then the next instrument. So everybody has the latest
             month before anybody has the one before it, and a later evening asks for one session.
    answer   ``answered``: each session of it counts on its own. One that is not there, not whole
             (``m15.whole``, ``m15.short``) or not on the day candle's footing is asked again after 5 and 15 minutes and half a day;
             after the fourth answer without it nothing before it is asked for a week (``floor``),
             and the candles after it are used. The latest session is given up only once there is a
             later one.
    lead     NIFTY 50 is asked for the latest session first, as for the daily candles: while Upstox
             has none of it, it is only late (2 hours) and nobody else is asked for it. A leader in
             trouble of its own (refused, silent, broken, cut) is stepped over: the next one leads

Every answer is in the store before the next request, so the pass goes on where it stopped.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import timedelta
from typing import Any, NamedTuple

from sudarshan.alerts.market.sessions import hours as session_hours
from sudarshan.alerts.market.sessions import key_day
from sudarshan.screener import chains, events
from sudarshan.screener.store import OWNER

from . import basis, m15
from . import governor as gov
from . import m15_rows as rows
from .days import Day, Unusable
from .m15_rows import Read15
from .rows import FAILED, OK, REFUSED, WAITING
from .settle import CUT, CUT_TRIES, HALF_DAY_MS, LATE, MIN_MS, RETRY_MIN, late_ms
from .slots import Slot, special

#: A session Upstox had nothing usable of is asked for again after this long.
FLOOR_MS = 7 * 24 * 60 * MIN_MS
#: Fewer sessions than this say nothing of how the volumes are counted.
FEW = 5
#: How many of the instruments in trouble /health names.
NAMED = 5


class Ask(NamedTuple):
    """One request: an instrument, and the sessions it lacks between two days (ascending)."""

    want: Any
    lacking: tuple[int, ...]

    @property
    def first(self):
        return key_day(self.lacking[0])

    @property
    def last(self):
        return key_day(self.lacking[-1])


class Answered(NamedTuple):
    read: Read15
    #: The sessions that are good now; no candle at all: a special one Upstox has none of.
    good: dict[int, tuple[m15.Quarter, ...]]


def _short(
    got: Mapping[int, tuple[m15.Quarter, ...]],
    days: Mapping[int, Day],
    after: int,
    hours_of: Callable[[int], m15.Hours | None],
) -> set[int]:
    """The sessions a share without derivatives lost a part of (``m15.short``). None up to ``after``,
    where the volumes count the shares of before a split; and none at all when most of the sessions
    look so: then the day and the quarter hours are counted differently, and it is no hole."""
    told = {
        session: m15.short(rows_, days[session], hours)
        for session, rows_ in got.items()
        if rows_ and session > after and session in days and (hours := hours_of(session))
    }
    found = {session for session, lost in told.items() if lost}
    return found if len(told) < FEW or len(found) * 2 <= len(told) else set()


def failed(
    read: Read15, kind: str, now: int, stuck_at: int = 0, *, newest: bool = False
) -> Read15:
    """The reading after a try that gave nothing for ``stuck_at``; ``newest``: no later session is
    there yet, so it is not given up."""
    tries = read.tries + 1 if (read.trouble, read.stuck_at) == (kind, stuck_at) else 1
    if kind == CUT and tries >= CUT_TRIES and not newest:
        return read.with_(state=OK, trouble=None, stuck_at=0, floor=stuck_at, floor_at=now,
                          tries=0, next_at=0, updated_at=now)  # fmt: skip
    if kind == gov.REFUSED or (kind == CUT and tries >= CUT_TRIES - 1):
        wait = HALF_DAY_MS
    else:
        wait = RETRY_MIN[min(tries, len(RETRY_MIN)) - 1] * MIN_MS
    return read.with_(state=REFUSED if kind == gov.REFUSED else FAILED, trouble=kind,
                      stuck_at=stuck_at, tries=tries, next_at=now + wait, updated_at=now)  # fmt: skip


def answered(
    read: Read15,
    lacking: Sequence[int],
    got: Mapping[int, tuple[m15.Quarter, ...]],
    *,
    days: Mapping[int, Day],
    held: Mapping[int, Day],
    steady: bool,
    hours_of: Callable[[int], m15.Hours | None],
    is_special: Callable[[int], bool],
    slot: Slot,
    now: int,
    index: bool = False,
    quarters_of: Callable[[int], Collection[int]] = lambda session: (),
    old_shares_to: int = 0,
) -> Answered:
    """What an answer means for the sessions asked for (``lacking``). ``days``: their day candles;
    ``held``: the sessions held before, as days; ``steady``: it trades in every session;
    ``quarters_of``: the quarter hours the leading index has of a session (none: not held);
    ``old_shares_to``: the last session whose volumes count the shares of before a split. Pure."""
    good: dict[int, tuple[m15.Quarter, ...]] = {}
    stuck: list[int] = []  # what is still missing, the newest first
    lost = set() if steady else _short(got, days, old_shares_to, hours_of)

    def all_there(session: int, candles: tuple[m15.Quarter, ...]) -> bool:
        if not steady:
            return session not in lost
        hours = hours_of(session)
        if hours is None:
            return False
        if m15.whole(candles, hours, quarters_of(session) or None):
            return True
        # an index has nobody to be held to: the same hole in its middle to the last try is the
        # exchange's own, and with it accepted the shares' holes at that hour are none
        last_try = (read.trouble, read.stuck_at) == (CUT, session) and read.tries + 1 >= CUT_TRIES
        return index and last_try and m15.ends(candles, hours)

    for session in sorted(lacking, reverse=True):
        candles, odd = got.get(session, ()), is_special(session)
        fits = bool(candles) and m15.agrees(m15.as_day(session, candles), days[session])
        if fits and (odd or all_there(session, candles)):
            good[session] = candles
        elif odd and (slot.final or session < slot.target):
            good[session] = ()  # Upstox had the night: it has none of that session
        else:
            stuck.append(session)
    read = read.with_(read_at=now, updated_at=now, old_shares_to=_old_shares(read, held, good))
    if not stuck:
        if read.trouble == LATE and slot.target not in lacking:
            return Answered(read, good)  # older sessions came; the latest one is still late
        return Answered(read.with_(state=OK, trouble=None, stuck_at=0, tries=0, next_at=0), good)
    if stuck[0] == slot.target and not got.get(slot.target):  # Upstox has none of it yet
        if len(stuck) == 1:
            late = read.with_(state=WAITING, trouble=LATE, stuck_at=slot.target, tries=0,
                              next_at=now + late_ms(slot))  # fmt: skip
            return Answered(late, good)
        stuck = stuck[1:]  # an older one is cut: its tries go on being counted
    return Answered(failed(read, CUT, now, stuck[0], newest=stuck[0] == slot.target), good)


def _old_shares(read: Read15, held: Mapping[int, Day], good: Mapping[int, tuple]) -> int:
    """The last session whose volumes were not adjusted with its prices (basis.rebased)."""
    both = [s for s in sorted(good) if good[s] and s in held]
    if not both:
        return read.old_shares_to
    moved = basis.rebased([held[s] for s in both], [m15.as_day(s, good[s]) for s in both])
    return max(read.old_shares_to, moved.old_shares_to or 0)


class Reader15:
    """The 15-minute candles' state beside the daily reader's."""

    def __init__(self, store: Any, governor: gov.Governor, book: Any, calendar: Any):
        self.store, self.governor, self.book, self.calendar = store, governor, book, calendar
        self.reads: dict[str, Read15] = {}
        self.wanted: list[Any] = []
        self.requests = 0

    def hours_of(self, session: int) -> m15.Hours | None:
        """A session's hours in the cash market: a special one's are its own window's."""
        day = key_day(session)
        found = session_hours("NSE_EQ", events.day_window(self.calendar, day), day=day)
        return None if found is None else m15.Hours(*found)

    def follow(self, wanted: Sequence[Any]) -> None:
        self.wanted = [w for w in wanted if w.symbol != chains.VIX and not w.days_only]

    async def load(self) -> None:
        """The candles kept, one instrument a read, so the loop runs on in between."""
        self.reads = await self.store.aread(OWNER, rows.reads)
        for key in self.reads:
            held = await self.store.aread(OWNER, lambda tx, key=key: rows.sessions_of(tx, key))
            if held:
                self.book.put_m15(key, {s: m15.unpack(p) for s, p in held}, 0)
            self.book.old_shares_m15(key, self.reads[key].old_shares_to)

    def clear(self) -> None:
        self.reads = {}

    def drop(self, keys: Sequence[str]) -> None:
        for key in keys:
            self.reads.pop(key, None)

    # ---- what is missing -------------------------------------------------------------------------
    def _lacking(self, want: Any, upto: int, now: int) -> list[int]:
        """The sessions up to ``upto`` still to be asked for, oldest first."""
        read = self.reads.get(want.key)
        floor = read.floor if read is not None and now - read.floor_at < FLOOR_MS else 0
        return [s for s in self.book.lacking(want.key) if floor < s <= upto]

    def _lead(self) -> Any | None:
        """Whose answer says whether Upstox has the newest session's candles: the first in the list
        with no trouble of its own."""
        for want in self.wanted:
            read = self.reads.get(want.key)
            if read is None or read.trouble in (None, LATE):
                return want
        return None

    def next(self, slot: Slot, now: int) -> Ask | None:
        """The next request: whoever lacks the newest session, the first in the list among equals."""
        lead = self._lead()
        late = lead is not None and slot.target in self._lacking(lead, slot.target, now)
        best: Ask | None = None
        for want in self.wanted:
            read, before = self.reads.get(want.key), late and want is not lead
            if read is not None and read.next_at > now:
                if read.trouble != LATE:
                    continue
                before = True  # the latest session is late; the ones before it are asked for
            upto = slot.target - 1 if before else slot.target
            lacking = self._lacking(want, upto, now)
            if lacking and (best is None or lacking[-1] > best.lacking[-1]):
                since = key_day(lacking[-1]) - timedelta(days=m15.CHUNK_DAYS - 1)
                best = Ask(want, tuple(s for s in lacking if key_day(s) >= since))
        return best

    # ---- one request -----------------------------------------------------------------------------
    async def ask(self, ask: Ask, slot: Slot, clock: Callable[[], int]) -> None:
        """Ask and keep; ``governor.NoAnswer`` when nothing usable came back."""
        want = ask.want
        self.requests += 1
        payload = await self.governor.candles_15(want.key, ask.first, ask.last)
        try:
            got = m15.read(
                payload, index=want.index, last=ask.lacking[-1], hours_of=self.hours_of
            )
        except Unusable as exc:
            raise gov.NoAnswer(gov.BROKEN, str(exc)) from None
        read = self.reads.get(want.key) or Read15(want.key, want.symbol)
        found = answered(
            read.with_(symbol=want.symbol), ask.lacking, got,
            days=self.book.days_of(want.key, ask.lacking),
            held=self.book.held_m15(want.key, ask.lacking),
            steady=want.steady, hours_of=self.hours_of,
            is_special=lambda session: special(self.calendar, session), slot=slot, now=clock(),
            index=want.index, quarters_of=lambda session: self._leading(want, session),
            old_shares_to=self.book.old_shares(want.key),
        )  # fmt: skip
        await self._keep(found.read, {s: m15.pack(rows_) for s, rows_ in found.good.items()})

    def _leading(self, want: Any, session: int) -> Collection[int]:
        """The quarter hours of a session the first other index that holds it has."""
        for other in self.wanted:
            if other.index and other.key != want.key:
                if found := self.book.quarters_m15(other.key, session):
                    return found
        return ()

    async def no_answer(self, ask: Ask, kind: str, now: int) -> None:
        read = self.reads.get(ask.want.key) or Read15(ask.want.key, ask.want.symbol)
        await self._keep(failed(read, kind, now, ask.lacking[-1]), {})

    async def _keep(self, read: Read15, good: Mapping[int, bytes]) -> None:
        since = self.book.window_m15(read.key)

        def write(tx) -> None:
            rows.keep(tx, read.key, good, since)
            rows.put(tx, read)

        await self.store.awrite(OWNER, write)
        self.reads[read.key] = read
        if good:
            self.book.put_m15(read.key, {s: m15.unpack(p) for s, p in good.items()}, since)
        self.book.old_shares_m15(read.key, read.old_shares_to)

    # ---- how far it is ---------------------------------------------------------------------------
    def sessions_ready(self) -> int:
        """How many earlier sessions of candles nine in ten of the instruments hold, up to the
        latest one; 0 while they are still being read."""
        counts = sorted(self.book.usable_m15(want.key) for want in self.wanted)
        return counts[len(counts) // 10] if counts else 0

    def status(self, target: int, now: int) -> dict[str, Any]:
        left = {want.symbol: self._lacking(want, target, now) for want in self.wanted}
        trouble = [w.symbol for w in self.wanted if (r := self.reads.get(w.key)) and r.trouble]
        return {
            "wanted": len(self.wanted), "ready": sum(1 for lacking in left.values() if not lacking),
            "sessions": self.sessions_ready(), "in_trouble": trouble[:NAMED],
            "requests": self.requests,
        }  # fmt: skip


__all__ = ["Answered", "Ask", "Reader15", "answered", "failed"]
