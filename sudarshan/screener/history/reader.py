"""The job that reads past days: what is missing, one request at a time, resumed where it stopped.

    the switch   the feed's governor, asked of the feed's /health once a minute. Off (as shipped)
                 the book is empty and nothing is asked; the days in the store stay for the day it
                 is on again. A feed that does not answer changes nothing.
    who          ``wanted_of``: the indices, every F&O stock, the shares the active screens look
                 at, those an entry was made on in the last sessions, and the shares of a NIFTY
                 100, 200 or 500 an active screen checks after the close; at most LIMIT. The last
                 two are read by the day only (``Want.days_only``).
    when         slots.py: from 16:10 up to today, from 06:30 for what is missing up to yesterday.
    how          NIFTY 50 first: while Upstox has not published the session for it, nobody else is
                 asked (in trouble of its own, it is stepped over: the next one leads). Then one
                 instrument after the other, PACE_S apart (at most 100 a minute of
                 the 150 the governor gives this service), each for its whole range, so what is
                 held always stands on one footing (settle.py says what an answer means).
                 Then the 15-minute candles of earlier days (m15_reader.py), the same way. At most
                 HALF_HOUR_MOST requests in any half hour, of the 600 the governor gives.
    failures     one instrument's: counted and tried later (settle.failed); MISSES_MAX in a row,
                 or a failure of the way there (governor.WHOLE): the whole pass rests.

Every answer is in the store before the next one is asked, with the instrument's state beside it,
so a stop, a crash or the end of a slot loses at most the one in flight. Nothing here runs on a
run's path: the runs read the book (book.py).
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.autologin.schedule import IST
from sudarshan.feed.rest import MarketHours
from sudarshan.screener import chains, universe
from sudarshan.screener.store import OWNER, StoreError

from . import book as past_book
from . import chain as day_chain
from . import days as past_days
from . import governor as gov
from . import m15_reader, m15_rows, rows, settle
from .slots import EVENING, Slot, slot_at, special

log = logging.getLogger("sudarshan.screener.history")

#: The indices past days are kept for; the first one that has them leads every pass.
INDICES = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", chains.VIX)
CASH = frozenset({"NSE_EQ", "BSE_EQ"})
#: The most instruments past days are kept for: 215 F&O stocks, the indices, the 300 or so shares of
#: NIFTY 500 that are neither, and 120 more.
LIMIT = 640
#: Sessions an entry's instrument is still read for (its exits are measured over 5).
ENTRY_SESSIONS = 9
#: Calendar days asked for: KEEP_SESSIONS sessions and the holidays among them.
SPAN_DAYS = 930
PACE_S = 0.6
HALF_HOUR_MS, HALF_HOUR_MOST = 30 * 60_000, 500
IDLE_S = 20.0
SWITCH_EVERY_MS = 60_000
WANTED_EVERY_MS = 10 * 60_000
#: So many instruments in a row that got no answer: Upstox is not well, the pass rests.
MISSES_MAX = 4
REST_MS = 10 * 60_000
QUIET_MAX_MS = 30 * 60_000
#: An instrument nobody asks for any more keeps its days this long (its entries' returns read
#: them), and at most KEEP_MORE of those are kept: the 300 or so shares only a NIFTY 500 screen looks
#: at stay while it is paused, and while a restarted service has not built its universes yet.
KEEP_MS = 130 * 24 * 3_600_000
KEEP_MORE = 400
#: How many of the instruments in trouble /health names.
NAMED = 5
SWITCH = "past_days"


class Want(NamedTuple):
    """An instrument past days are kept for."""

    key: str
    symbol: str
    index: bool = False
    #: It trades in every session (an index, a share with derivatives).
    steady: bool = False
    #: Its 15-minute candles are not kept: nothing reads them (an entry measured by the day, a
    #: share only a NIFTY 100, 200 or 500 screen looks at).
    days_only: bool = False


def wanted_of(
    master: Any,
    day,
    members: Iterable[Any],
    entries: Iterable[tuple[str, str]],
    listed: Iterable[Any] = (),
) -> list[Want]:
    """Who past days are kept for, the most needed first (LIMIT cuts the end), from the master
    contract; ``universe.MasterUnavailable`` while it is being downloaded, after a download that
    failed, and while it lists no index (the table emptied and not filled again): the list held
    stays, and with it the days kept."""
    download = master.download()
    if download is not None and download[0] != "success":
        raise universe.MasterUnavailable  # being downloaded, or the download failed
    indices = {row.symbol: row for row in master.rows("NSE_INDEX")}
    if not any(name in indices for name in INDICES):
        raise universe.MasterUnavailable  # an emptied table lists nobody: nobody is forgotten for it
    found = {
        indices[name].key: Want(indices[name].key, name, True, True)
        for name in INDICES
        if name in indices
    }
    stocks = universe.fno_stocks(master.cash("NSE"), master.rows("NFO", ["FUT"]), day)
    for member in stocks:
        found.setdefault(member.key, Want(member.key, member.symbol, steady=True))
    for member in members:
        if member.segment in CASH:
            found.setdefault(member.key, Want(member.key, member.symbol, steady=member.cas))
    for key, symbol in entries:
        if key.partition("|")[0] in CASH:
            found.setdefault(key, Want(key, symbol, days_only=True))
    for member in listed:
        found.setdefault(member.key, Want(member.key, member.symbol, days_only=True))
    return list(found.values())


class Reader:
    """The past days' part of the service: the switch, the pass and its state."""

    def __init__(
        self,
        store: Any,
        governor: gov.Governor,
        *,
        calendar: Any,
        hours: Any,
        clock: Callable[[], int],
        master: Any = None,
        members: Callable[[], Iterable[Any]] = tuple,
        listed: Callable[[], Iterable[Any]] = tuple,
        events: Callable[[str, int], Sequence[tuple[str, int]] | None] | None = None,
        changed: Callable[[], None] = lambda: None,
    ):
        self.store, self.governor = store, governor
        self.calendar, self.hours, self.clock = calendar, hours, clock
        self.master, self.members, self.events = master, members, events
        #: The shares only a NIFTY 100, 200 or 500 screen looks at (M9.2 D4).
        self.listed = listed
        #: Called when the switch turned: the screens say so at once.
        self.changed = changed
        self.book = past_book.Book()
        #: The day's option chains, kept in the evening before the daily candles are asked for.
        self.chains = day_chain.Chains(store, governor, master, clock)
        #: The 15-minute candles of earlier days, asked for once no daily candle is due.
        self.m15 = m15_reader.Reader15(store, governor, self.book, calendar)
        self.wanted: list[Want] = []
        self.slot: Slot | None = None
        self.requests = 0
        #: When the candle requests of the last half hour were made.
        self._sent: deque[int] = deque()
        self._known = False
        self._switch_at = 0
        self._wanted_at = 0
        self._quiet_until = 0
        self._misses = 0
        self._told: tuple | None = None
        self._said: str | None = None

    async def aclose(self) -> None:
        await self.governor.aclose()

    # ---- the switch ------------------------------------------------------------------------------
    async def follow_switch(self, now: int) -> None:
        if not self._known:  # what the last run knew, until the feed answers
            self._known = True
            kept = await self.store.aread(OWNER, lambda tx: tx.meta_get(SWITCH))
            if kept == "on":
                await self._turn(True, now, keep=False)
        elif now - self._switch_at < SWITCH_EVERY_MS:
            return
        self._switch_at = now
        on = await self.governor.switched_on()
        if on is not None and on != self.book.on:
            await self._turn(on, now)

    async def _turn(self, on: bool, now: int, *, keep: bool = True) -> None:
        if keep:
            word = "on" if on else "off"
            await self.store.awrite(OWNER, lambda tx: tx.meta_set(SWITCH, word, now))
            log.info("past days are switched %s (the price feed's request governor)", word)
        self.book.on = on
        if on:
            await self._load()
        else:
            self.book.clear()
            self.m15.clear()
            self.slot, self._told = None, None
        self.changed()

    async def _load(self) -> None:
        """The book from the store, one instrument a read, so the loop runs on in between."""
        reads = await self.store.aread(OWNER, rows.reads)
        for key, read in reads.items():
            days = await self.store.aread(OWNER, lambda tx, key=key: rows.days_of(tx, key))
            self.book.put(read, days or None)
        await self.m15.load()
        if reads:
            log.info("past days of %d instruments are loaded", len(reads))

    # ---- one step --------------------------------------------------------------------------------
    async def step(self) -> float:
        """The next thing to do; the seconds until the one after it."""
        now = self.clock()
        await self.follow_switch(now)
        if not self.book.on:
            return IDLE_S
        await self._keep_moved(now)
        slot = slot_at(now, self.calendar, self.hours)
        if slot != self.slot or now - self._wanted_at >= WANTED_EVERY_MS:
            if slot != self.slot:
                self._quiet_until = self._misses = 0
            self.slot = slot
            await self._look_again(now)
        if slot is None or now < self._quiet_until:
            return IDLE_S
        if slot.kind == EVENING and await self._chain(slot, now):
            return PACE_S
        if (full := self._full_ms(now)) > 0:
            return min(full / 1000, IDLE_S)
        want = self._next(slot, now)
        if want is not None:
            await self._ask(want, slot, now)
            return PACE_S
        ask = self.m15.next(slot, now)
        if ask is None:
            self._say_done(slot)
            return IDLE_S
        await self._ask_15(ask, slot)
        return PACE_S

    def _full_ms(self, now: int) -> int:
        """How long until one more candle request stays within HALF_HOUR_MOST."""
        while self._sent and now - self._sent[0] >= HALF_HOUR_MS:
            self._sent.popleft()
        return 0 if len(self._sent) < HALF_HOUR_MOST else self._sent[0] + HALF_HOUR_MS - now

    async def _chain(self, slot: Slot, now: int) -> bool:
        """One of today's option chains, before anything else; whether one was asked for.

        A refusal of the way there rests the chains alone, never the pass: the candles are asked
        next, and a way that is closed to them too says so to the first one, which rests the pass
        as ever. So a chain call that is refused evening after evening (a route the governor does
        not take, a share of its own used up) holds no candle back."""
        await self.chains.begin(slot.target)
        try:
            asked = await self.chains.step(now)
        except gov.NoAnswer as exc:
            self.chains.rest(self.clock() + self._rest_ms(exc))
            if exc.kind == gov.OFF:
                self._switch_at = 0
            self._say(exc)
            return True
        self.requests += asked
        return asked

    async def _look_again(self, now: int) -> None:
        """Who is wanted now, and who is not kept any longer."""
        self._wanted_at = now
        if self.master is None:
            return
        today = datetime.fromtimestamp(now / 1000, IST).date()
        since = day_key(today - timedelta(days=2 * ENTRY_SESSIONS))
        members, listed = list(self.members()), list(self.listed())
        entries = await self.store.aread(OWNER, lambda tx: rows.entry_keys(tx, since))
        try:
            found = await asyncio.to_thread(wanted_of, self.master, today, members, entries, listed)
        except universe.MasterUnavailable:
            return  # the list held stays; asked again in ten minutes
        self.wanted = found[:LIMIT]
        self.m15.follow(self.wanted)
        self.book.over((want.key for want in found[LIMIT:]), LIMIT)
        await self._forget(now)

    async def _forget(self, now: int) -> None:
        wanted = {want.key for want in self.wanted}
        extra = [r for key, r in self.book.reads().items() if key not in wanted]
        extra.sort(key=lambda read: -(read.read_at or read.updated_at))
        gone = [
            read.key
            for at, read in enumerate(extra)
            if at >= KEEP_MORE or now - (read.read_at or read.updated_at) > KEEP_MS
        ]
        if gone:
            await self.store.awrite(
                OWNER, lambda tx: rows.forget(tx, gone) + m15_rows.forget(tx, gone)
            )
            self.book.drop(gone)
            self.m15.drop(gone)
            log.info("past days of %d instruments no screen uses were removed", len(gone))

    def _lead(self) -> Want | None:
        """The instrument whose answer says whether Upstox has published the session: the first with
        no trouble of its own (refused, empty, silent, broken, cut), so NIFTY 50's holds nobody back."""
        reads = self.book.reads()
        for want in self.wanted:
            read = reads.get(want.key)
            if read is None or (read.state != rows.EMPTY and read.trouble in (None, settle.LATE)):
                return want
        return None

    def _next(self, slot: Slot, now: int) -> Want | None:
        lead = self._lead()  # None: everybody is in trouble, and each is asked when it is due
        if lead is not None and not self._complete(lead, slot):
            return lead if self._due(lead, now) else None
        for want in self.wanted:
            if not self._complete(want, slot) and self._due(want, now):
                return want
        return None

    def _complete(self, want: Want, slot: Slot) -> bool:
        read = self.book.reads().get(want.key)
        return read is not None and read.complete_to >= slot.target

    def _due(self, want: Want, now: int) -> bool:
        read = self.book.reads().get(want.key)
        return read is None or read.next_at <= now

    # ---- one instrument --------------------------------------------------------------------------
    async def _ask(self, want: Want, slot: Slot, now: int) -> None:
        last = key_day(slot.target)
        first = last - timedelta(days=SPAN_DAYS)
        read = self.book.reads().get(want.key) or rows.Read(want.key, want.symbol, rows.WAITING)
        self.requests += 1
        self._sent.append(now)
        try:
            payload = await self.governor.days(want.key, first, last)
            got = past_days.read(
                payload, index=want.index, through=slot.target, keep=past_book.KEEP_SESSIONS
            )
        except gov.NoAnswer as exc:
            await self._no_answer(read, exc)
            return
        except past_days.Unusable as exc:
            await self._no_answer(read, gov.NoAnswer(gov.BROKEN, str(exc)))
            return
        self._misses, self._said = 0, None
        now = self.clock()  # the answer may have taken a minute
        held = await self.store.aread(OWNER, lambda tx: rows.days_of(tx, want.key))
        settled = settle.answered(
            self._listed(read, held, slot, now).with_(symbol=want.symbol), held, got,
            slot=slot, asked_from=day_key(first), steady=want.steady, index=want.index,
            sessions=self._sessions(want), now=now,
            special=special(self.calendar, slot.target),
        )  # fmt: skip
        await self._keep(settled.read, settled.days)

    def _sessions(self, want: Want) -> Sequence[int]:
        """The leading index's sessions, for a share that trades in every one."""
        lead = self._lead()
        if lead is None or not lead.index or lead.key == want.key:
            return ()
        return self.book.sessions(lead.key)

    def _listed(self, read: rows.Read, held, slot: Slot, now: int) -> rows.Read:
        """A split, a bonus or rights the portfolio knows of, since the last day held: only a
        history that moved shows it was adjusted (settle.answered)."""
        if self.events is None or not held or read.seen_session is not None:
            return read
        for kind, day in self.events(read.key, now) or ():
            if kind in past_book.FOOTING_KINDS and held[-1].session < day <= slot.target:
                return read.with_(seen_session=day, seen_close=None)
        return read

    async def _keep(self, read: rows.Read, days) -> None:
        def write(tx) -> None:
            if days is not None:
                rows.replace(tx, read.key, days)
            rows.put(tx, read)

        await self.store.awrite(OWNER, write)
        self.book.put(read, days)

    async def _ask_15(self, ask: m15_reader.Ask, slot: Slot) -> None:
        self._sent.append(self.clock())
        try:
            await self.m15.ask(ask, slot, self.clock)
        except gov.NoAnswer as exc:
            if not self._missed(exc):
                await self.m15.no_answer(ask, exc.kind, self.clock())
            return
        self._misses, self._said = 0, None

    async def _no_answer(self, read: rows.Read, exc: gov.NoAnswer) -> None:
        if not self._missed(exc):
            await self._keep(settle.failed(read, exc.kind, self.clock()), None)

    def _missed(self, exc: gov.NoAnswer) -> bool:
        """A request that gave nothing: whether it was the way there, which rests the whole pass,
        and so counts against no instrument."""
        now = self.clock()
        if exc.whole:
            self._rest(exc)
            return True
        self._misses += 1
        if self._misses >= MISSES_MAX:
            self._misses, self._quiet_until = 0, now + REST_MS
            log.warning(
                "%d instruments in a row got no past days (the last one: %s); the reading goes on "
                "in %d minutes", MISSES_MAX, exc, REST_MS // 60_000,
            )  # fmt: skip
        return False

    def _rest(self, exc: gov.NoAnswer) -> None:
        """The way there is closed: nobody is asked for a while."""
        self._quiet_until = self.clock() + self._rest_ms(exc)
        if exc.kind == gov.OFF:
            self._switch_at = 0  # asked again at once: it was switched off meanwhile
        self._say(exc)

    def _rest_ms(self, exc: gov.NoAnswer) -> int:
        return min(max(exc.retry_ms, self.pause_ms(exc.kind)), QUIET_MAX_MS)

    @staticmethod
    def pause_ms(kind: str) -> int:
        """The shortest rest after a failure of the way there."""
        return {gov.TOKEN: REST_MS, gov.FAULT: QUIET_MAX_MS}.get(kind, gov.RETRY_MS)

    async def _keep_moved(self, now: int) -> None:
        """What the runs saw today (a price on another footing), kept so that tonight's answer is
        held to it, and a restart still knows."""
        while self.book.notes:
            key, (session, close) = self.book.notes.popitem()
            read = self.book.reads().get(key)
            if read is not None:
                log.info(
                    "%s: today's previous close and the stored close do not match, or a split, a "
                    "bonus or rights is listed for today; its earlier days are not used today",
                    read.symbol,
                )
                await self._keep(
                    read.with_(seen_session=session, seen_close=close, updated_at=now), None
                )

    # ---- words for the journal and /health -------------------------------------------------------
    def _say(self, exc: gov.NoAnswer) -> None:
        if self._said == exc.kind:
            return
        self._said = exc.kind
        level = logging.ERROR if exc.kind == gov.FAULT else logging.INFO
        log.log(level, "the reading of past days rests: %s", exc)

    def _say_done(self, slot: Slot) -> None:
        facts = past_book.facts(self.book.reads(), self.wanted, slot.target)
        told = (slot.target, facts["ready"])
        if facts["ready"] and told != self._told:
            self._told = told
            log.info(
                "past days are complete up to %d for %d of %d instruments",
                slot.target, facts["ready"], facts["wanted"],
            )  # fmt: skip

    def sessions_ready(self) -> int:
        """How many past sessions a screen can count on: those of the leading index, once nine in
        ten of the instruments are complete; 0 while they are still being read. A NIFTY 500 screen
        just switched on, whose shares are read tonight, says nothing about the others."""
        base = [want for want in self.wanted if not want.days_only]
        lead, facts = self._lead(), past_book.facts(self.book.reads(), base, self.target())
        if lead is None or facts["ready"] * 10 < facts["wanted"] * 9:
            return 0
        return len(self.book.sessions(lead.key))

    def target(self) -> int:
        """The session the days should be complete up to: the slot's, or the last one asked."""
        if self.slot is not None:
            return self.slot.target
        return max((read.complete_to for read in self.book.reads().values()), default=0)

    def status(self) -> dict[str, Any]:
        """/health: the switch, how far the days reach and who is missing."""
        if not self.book.on:
            return {"switch": "off" if self._known else "not known"}
        target = self.target()
        reads = self.book.reads()
        trouble = [w.symbol for w in self.wanted if (r := reads.get(w.key)) and r.trouble]
        return {
            "switch": "on",
            "up_to": target or None,
            **past_book.facts(reads, self.wanted, target),
            "left_out": self.book.left_out,
            "in_trouble": trouble[:NAMED],
            "requests": self.requests,
            "candles_15": self.m15.status(target, self.clock()),
            "option_chains": self.chains.status(),
        }


def past_book_of(service: Any) -> past_book.Book | None:
    """The days before today for the runs; None while they are switched off."""
    reader = (getattr(service, "parts", None) or {}).get("past")
    return reader.book if reader is not None and reader.book.on else None


def past_sessions(service: Any) -> int | None:
    """``Reader.sessions_ready``; None while past days are switched off."""
    return None if past_book_of(service) is None else service.parts["past"].sessions_ready()


def sessions_15(service: Any) -> int | None:
    """How many earlier sessions of 15-minute candles a screen can count on; None while past days
    are switched off."""
    return None if past_book_of(service) is None else service.parts["past"].m15.sessions_ready()


def _made(service: Any) -> Reader:
    settings, calendar = service.settings, service.ensure_calendar()

    def members() -> Iterable[Any]:
        source = service.parts.get("source")
        return source.followed() if source is not None else ()

    def listed() -> Iterable[Any]:
        source = service.parts.get("source")
        return source.listed() if source is not None else ()

    dates = service.parts.get("exdates")
    return Reader(
        service.store,
        gov.Governor(settings.feed_url),
        calendar=calendar,
        hours=MarketHours(calendar),
        clock=lambda: service.clock(),
        master=universe.Master(settings.openalgo_db) if settings.openalgo_db else None,
        members=members,
        listed=listed,
        events=dates.of_key if dates is not None else None,
        changed=service.screens_changed,
    )


async def run_past(service: Any) -> None:
    """The job "past": see the module's words. ``/health`` shows it as ``parts.past``."""
    if service.store is None:
        return
    reader = service.parts["past"] = _made(service)
    while True:
        try:
            wait = await reader.step()
        except StoreError:
            log.exception("past days could not be kept; trying again in five minutes")
            wait = 300.0
        except Exception:
            log.exception("the reading of past days failed at a step; it goes on in a minute")
            wait = 60.0
        await asyncio.sleep(wait)


__all__ = [
    "INDICES", "LIMIT", "Reader", "Want", "past_book_of", "past_sessions", "run_past", "sessions_15",
    "wanted_of",
]  # fmt: skip
