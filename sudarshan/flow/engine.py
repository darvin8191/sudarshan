"""What is counted now, kept and shown: the instruments, their day, and who is looking (D17).

One ``Track`` for each instrument of the day: NIFTY's and BANKNIFTY's near futures and the owner's
list. Its ``Count`` (count.py) turns pictures into minutes; this module gives it the instrument's own
session, hands what must be kept to the store, and what a page may see to the push.

* **The day.** The near future is the one that expires first, on or after today, so it rolls to the
  next month's on the first day after an expiry; each day's record names the contract it was that
  day. A day's minutes stay in memory until the day is over; past days are read from the store.
* **Continuity.** The feed's health says when its Upstox socket dropped, came back or when the feed
  restarted: every count is then cut (``Count.cut``) and what traded meanwhile is a gap.
* **The store.** ``dirty`` says something must be written: a closed minute, a gap, a mark that moved
  since the last write. ``writes`` hands out all of it as one transaction and ``written`` lets go of
  it once it is on the disk, so a write that failed is tried again whole.
* **The pages.** An open page holds an instrument for LEASE_S; ``updates`` gives what changed for the
  instruments held: every minute closed since the last one, once, and the one forming.

Everything runs on the service's event loop; nothing here blocks or opens anything.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sudarshan import regimes
from sudarshan.alerts.market import sessions
from sudarshan.autologin.schedule import IST, TradingCalendar
from sudarshan.flow import contract as c
from sudarshan.flow.count import Bar, Count, Gap, Mark
from sudarshan.flow.master import Instrument
from sudarshan.flow.rows import row_for
from sudarshan.flow.store import Kept, Write

log = logging.getLogger("sudarshan.flow")

#: Without a health frame for this long (it comes every 5 s) the feed is taken to be down.
HEALTH_STALE_MS = 15_000
#: Where a count stands is written at least this often while it moves.
SAVE_EVERY_MS = 60_000


@dataclass
class Track:
    """One instrument's day."""

    instrument: Instrument
    #: Its continuous trading today (epoch ms), or None on a day it does not trade.
    span: tuple[int, int] | None
    count: Count | None
    bars: list[Bar] = field(default_factory=list)
    gaps: list[Gap] = field(default_factory=list)
    #: How many of ``bars`` and ``gaps`` are on the disk, and the mark written with them.
    saved_bars: int = 0
    saved_gaps: int = 0
    saved_mark: Mark | None = None
    saved_ms: int = 0
    #: How many of ``bars`` the pages were given, and whether anything moved since.
    pushed: int = 0
    moved: bool = False


class Engine:
    def __init__(self, calendar: TradingCalendar, *, clock: Callable[[], int]):
        self.calendar, self.clock = calendar, clock
        #: The owner's list: its version and its (symbol, exchange) in order.
        self.version = 1
        self.added: list[tuple[str, str]] = []
        #: Today's instruments by id; an id of the list that today's master does not have is None.
        self.found: dict[str, Instrument | None] = {}
        self.day: date | None = None
        self.tracks: dict[str, Track] = {}  # by instrument key
        #: What the store keeps: each day's instruments.
        self.kept: dict[int, list[Instrument]] = {}
        self.keys_changed = asyncio.Event()
        self.refused = False
        #: The feed: whether its Upstox socket carries what was asked for, and which socket it is.
        self.live = False
        self.heard_ms: int | None = None
        self._socket: tuple[Any, Any] | None = None
        #: screen -> (the instrument's id, until when).
        self.leases: dict[str, tuple[str, int]] = {}
        #: The state each held instrument was last shown in: the clock changes it too.
        self._shown: dict[str, str] = {}
        #: Something a page that holds an instrument has not seen yet; something to write; the feed's
        #: first word on itself.
        self.changed = asyncio.Event()
        self.dirty = asyncio.Event()
        self.heard = asyncio.Event()

    # ---- the instruments of the day ------------------------------------------------------------
    def ids(self) -> list[str]:
        """What the page lists, in its order."""
        return [*c.NEAR, *(c.id_of(symbol, exchange) for symbol, exchange in self.added)]

    def keys(self) -> list[str]:
        """The instrument keys to follow: whatever trades today or on a later day."""
        return sorted(self.tracks)

    def today(self) -> date:
        return datetime.fromtimestamp(self.clock() / 1000, IST).date()

    def set_day(self, day: date, found: dict[str, Instrument | None],
                kept: dict[str, Kept]) -> None:  # fmt: skip
        """Today's instruments, with what the store has of today for each (by instrument key). An
        instrument that is counted already goes on as it is."""
        # after a start the service was down until now; later the instrument was not in the list
        why = c.RESTART if self.day is None else c.LET_GO
        if day != self.day:
            self.tracks = {}
        self.day, self.found = day, found
        tracks: dict[str, Track] = {}
        for ident in self.ids():
            instrument = found.get(ident)
            if instrument is None or _expired(instrument, day):
                continue
            # the near future comes first, so a contract that is also in the list keeps its name
            track = self.tracks.get(instrument.key) or tracks.get(instrument.key)
            if track is None:
                track = self._track(instrument, kept.get(instrument.key), why)
            tracks[instrument.key] = track
        if tracks.keys() != self.tracks.keys():
            self.keys_changed.set()
        self.tracks = tracks
        self._now_kept()

    def _track(self, instrument: Instrument, kept: Kept | None, why: str) -> Track:
        span = self._span(instrument, self.day)
        if span is None:
            return Track(instrument, None, None)
        count = Count(
            *span,
            midnight_ms=sessions.epoch_ms(self.day, 0),
            row_at=lambda price: row_for(price, instrument.tick, instrument.kind),
        )
        track = Track(instrument, span, count)
        if kept is not None:
            bars = list(kept.bars)
            forming = bars.pop() if kept.forming is not None else None
            count.resume(kept.mark, kept.row, forming, bars[-1].minute if bars else None, why)
            track.bars, track.gaps = bars, list(kept.gaps)
            track.saved_bars, track.saved_gaps = len(bars), len(kept.gaps)
            track.saved_mark, track.pushed = kept.mark, len(bars)
        return track

    def _span(self, instrument: Instrument, day: date) -> tuple[int, int] | None:
        """The instrument's continuous trading on ``day``: its segment's session, and for a contract
        that expires that day only to its own stop."""
        calendar = self.calendar
        own = None if calendar.trades_anyway(day) else calendar.day_window(day)
        segment = sessions.segment_of(instrument.key)
        found = sessions.session(segment, day, trading_day=calendar.is_trading_day(day), window=own)
        if found is None:
            return None
        end = found.end
        if instrument.expiry == day.isoformat():
            index = regimes.index_derivative(instrument.symbol)
            end = min(end, sessions.expiry_close(segment, day, index=index) or end)
        return found.start, end

    def _now_kept(self) -> None:
        """Today's instruments beside the kept days', once something was counted."""
        today = sessions.day_key(self.day)
        mine = {key: t.instrument for key, t in self.tracks.items() if t.count and t.count.mark()}
        others = {i.key: i for i in self.kept.get(today, ())}
        if mine:
            self.kept[today] = list({**others, **mine}.values())

    # ---- the feed ------------------------------------------------------------------------------
    def on_picture(self, key: str, frame: dict[str, Any], *, standing: bool = False) -> None:
        """One picture of an instrument. ``standing``: the one the feed holds now, asked for after a
        claim. It says nothing when a later one was taken; when it is the very one taken last, nothing
        came while this service was down, and the count goes on without a gap."""
        track = self.tracks.get(key)
        if track is None or track.count is None:
            return
        count = track.count
        at = frame.get("ts_recv")
        if standing and count.at is not None and isinstance(at, int) and at <= count.at:
            if at == count.at and self.live:
                count.rejoin(frame)
            return
        first = count.vtt is None
        taken = count.take(frame)
        if not taken.changed:
            return
        track.bars += taken.closed
        if taken.gap is not None:
            track.gaps.append(taken.gap)
            log.info("%s: %d not seen for %.0f s (%s)", track.instrument.symbol, taken.gap.volume,
                     (taken.gap.to_ms - taken.gap.from_ms) / 1000, taken.gap.why)  # fmt: skip
        if first:
            self._now_kept()
        if first or taken.closed or taken.gap is not None:
            self.dirty.set()
        self._move(track)

    def on_health(self, doc: dict[str, Any]) -> None:
        """The feed's word on itself: every 5 s, and at once when its Upstox socket changes."""
        live = doc.get("subscriptions_live") is True
        socket = (doc.get("started_at"), doc.get("connected_since"))
        restarted = self._socket is not None and socket[0] != self._socket[0]
        other = self._socket is not None and socket != self._socket
        if (self.live and not live) or other:
            self._cut()
        if restarted:
            self.keys_changed.set()  # it read its claims from its own file; ours is put again
        self._socket, self.heard_ms = socket, self.clock()
        self._live(live)
        self.heard.set()

    def on_claims(self, *, refused: bool) -> None:
        if refused != self.refused:
            self.refused = refused
            self._all_moved()

    def _cut(self) -> None:
        for track in self.tracks.values():
            if track.count is not None:
                track.count.cut(c.FEED_DOWN)

    def _live(self, live: bool) -> None:
        if live != self.live:
            self.live = live
            log.info("the price feed is %s", "connected to Upstox" if live else "not connected")
            self._all_moved()

    # ---- the clock -----------------------------------------------------------------------------
    def beat(self) -> None:
        """What time alone decides, a few times a second: minutes that are over, a feed gone
        silent, a mark that has moved for a minute, a page that went away."""
        now = self.clock()
        if self.live and self.heard_ms is not None and now - self.heard_ms > HEALTH_STALE_MS:
            self._cut()
            self._live(False)
        for track in self.tracks.values():
            if track.count is None:
                continue
            bar = track.count.close_due(now)
            if bar is not None:
                track.bars.append(bar)
                self.dirty.set()
                self._move(track)
            elif now - track.saved_ms >= SAVE_EVERY_MS and track.count.mark() != track.saved_mark:
                self.dirty.set()
        for screen in [s for s, (_, until) in self.leases.items() if until <= now]:
            del self.leases[screen]
        for ident in self.held():
            track, state = self.track_of(ident), self.standing(ident)["state"]
            if track is not None and state != self._shown.get(ident):
                self._shown[ident] = state
                self._move(track)

    # ---- the store -----------------------------------------------------------------------------
    def writes(self) -> list[tuple[Track, Write]]:
        """Everything not on the disk yet, one ``Write`` an instrument, each adding up."""
        out = []
        for track in self.tracks.values():
            mark = track.count.mark() if track.count is not None else None
            if mark is None or (mark == track.saved_mark and track.saved_bars == len(track.bars)):
                continue
            forming = track.count.bar
            out.append((track, Write(
                sessions.day_key(self.day), track.instrument, track.count.row, mark,
                tuple(track.bars[track.saved_bars :]), forming.copy() if forming else None,
                tuple(track.gaps[track.saved_gaps :]),
            )))  # fmt: skip
        return out

    def written(self, writes: Iterable[tuple[Track, Write]]) -> None:
        now = self.clock()
        for track, write in writes:
            track.saved_bars += len(write.closed)
            track.saved_gaps += len(write.gaps)
            track.saved_mark, track.saved_ms = write.mark, now

    # ---- the pages -----------------------------------------------------------------------------
    def hold(self, screen: str, ident: str | None) -> None:
        """A page holds an instrument for LEASE_S, or none any more. One that nobody held begins
        here: the page has read the minutes before, so only what closes from now on is pushed."""
        self.leases.pop(screen, None)
        if ident is None:
            return
        track = self.track_of(ident)
        if track is not None and ident not in self.held():
            track.pushed = len(track.bars)
        while len(self.leases) >= c.MAX_SCREENS:
            del self.leases[min(self.leases, key=lambda each: self.leases[each][1])]
        self.leases[screen] = (ident, self.clock() + c.LEASE_S * 1000)

    def held(self) -> list[str]:
        """The ids pages hold now."""
        now = self.clock()
        return sorted({ident for ident, until in self.leases.values() if until > now})

    def track_of(self, ident: str) -> Track | None:
        instrument = self.found.get(ident)
        return self.tracks.get(instrument.key) if instrument is not None else None

    def _move(self, track: Track) -> None:
        track.moved = True
        if self.leases:
            self.changed.set()

    def _all_moved(self) -> None:
        for track in self.tracks.values():
            self._move(track)

    def updates(self) -> list[dict[str, Any]]:
        """What changed for the instruments pages hold: the minutes closed since the last call, each
        once, and the one forming."""
        out = []
        for ident in self.held():
            track = self.track_of(ident)
            if track is None or not track.moved:
                continue
            out.append(self.update(ident, track))
        for track in self.tracks.values():  # a page reads what it missed by itself
            track.pushed, track.moved = len(track.bars), False
        return out

    def update(self, ident: str, track: Track) -> dict[str, Any]:
        """One instrument as it is now, from the minutes not pushed yet."""
        new = track.bars[track.pushed :]
        before = track.bars[track.pushed - 1].minute * 60 if track.pushed else None
        return {"id": ident, "day": self.day.isoformat(), "prev": before,
                **self.standing(ident), **now_of(track),
                "bars": [wire(bar) for bar in new] + forming_of(track)}  # fmt: skip

    def standing(self, ident: str) -> dict[str, Any]:
        """The instrument's state now, with its session's times: today's, else the next one."""
        now, instrument = self.clock(), self.found.get(ident)
        out: dict[str, Any] = {"now_ms": now, "state": c.UNKNOWN, "session": None, "next_ms": None}
        if instrument is None:
            return out
        if _expired(instrument, self.day):
            return {**out, "state": c.EXPIRED}
        track = self.tracks.get(instrument.key)
        span = track.span if track else None
        if span is not None:
            out["session"] = {"start_ms": span[0], "end_ms": span[1]}
        if span is None or now >= span[1]:
            out["state"], out["next_ms"] = c.CLOSED, self._next(instrument)
        elif now < span[0]:
            out["state"] = c.BEFORE
        elif self.refused:
            out["state"] = c.REFUSED
        elif not self.live:
            out["state"] = c.NO_FEED
        else:
            out["state"] = c.WAITING if track.count.vtt is None else c.COUNTING
        return out

    def _next(self, instrument: Instrument) -> int | None:
        """When it trades next; None for a contract that does not any more."""
        calendar = self.calendar
        found = sessions.next_session(
            sessions.segment_of(instrument.key), self.clock(),
            is_trading_day=calendar.is_trading_day,
            window_of=lambda day: None if calendar.trades_anyway(day) else calendar.day_window(day),
        )  # fmt: skip
        if found is None:
            return None
        day = sessions.key_day(found.key).isoformat()
        return None if instrument.expiry is not None and day > instrument.expiry else found.start

    def oldest_kept(self) -> int:
        """The first day that is kept: the tenth trading day before today (YYYYMMDD)."""
        day, left = self.day, c.KEEP_DAYS
        for _ in range(60):
            day -= timedelta(days=1)
            left -= self.calendar.is_trading_day(day)
            if left <= 0:
                break
        return sessions.day_key(day)

    def instrument_on(self, ident: str, day: int) -> Instrument | None:
        """Which instrument an id meant on a kept day: that day's near future, or the one named."""
        kept = self.kept.get(day, ())
        if ident in c.NEAR:
            return next((i for i in kept if i.near == ident), None)
        named = c.named(ident)
        return next((i for i in kept if (i.symbol, i.exchange) == named), None)

    def days_of(self, ident: str) -> list[int]:
        """The kept days of an id, the newest first."""
        return [day for day in sorted(self.kept, reverse=True) if self.instrument_on(ident, day)]


def _expired(instrument: Instrument, day: date) -> bool:
    return instrument.expiry is not None and instrument.expiry < day.isoformat()


# ---- what the page reads ------------------------------------------------------------------------
def wire(bar: Bar) -> list[Any]:
    """[its start (epoch s), open, high, low, close, not judged, [[row, sold, bought], ...]]."""
    return [bar.minute * 60, bar.o / 100, bar.h / 100, bar.l / 100, bar.c / 100, bar.unjudged,
            [[row, *bar.cells[row]] for row in sorted(bar.cells)]]  # fmt: skip


def wire_gap(gap: Gap) -> dict[str, Any]:
    return {"from_ms": gap.from_ms, "to_ms": gap.to_ms, "volume": gap.volume, "why": gap.why}


def wire_instrument(ident: str, instrument: Instrument | None) -> dict[str, Any]:
    if instrument is None:
        named = c.named(ident)
        symbol, exchange = named if named else (None, "NFO")
        return {"id": ident, "symbol": symbol, "exchange": exchange, "kind": None, "name": None,
                "expiry": None, "lot": None, "tick": None}  # fmt: skip
    return {"id": ident, "symbol": instrument.symbol, "exchange": instrument.exchange,
            "kind": instrument.kind, "name": instrument.name, "expiry": instrument.expiry,
            "lot": instrument.lot, "tick": instrument.tick / 100}  # fmt: skip


def forming_of(track: Track) -> list[list[Any]]:
    bar = track.count.bar if track.count is not None else None
    return [wire(bar)] if bar is not None else []


def now_of(track: Track) -> dict[str, Any]:
    """Where today's count stands."""
    count = track.count
    mark = count.mark() if count is not None else None
    bar = count.bar if count is not None else None
    return {**sums(mark, count.row if count is not None else None, track.gaps),
            "forming": bar.minute * 60 if bar is not None else None}  # fmt: skip


def sums(mark: Mark | None, row: int | None, gaps: Iterable[Gap]) -> dict[str, Any]:
    """The day's figures that are in no minute, and the last price with its time."""
    return {
        "row": row / 100 if row else None,
        "since_ms": mark.since_ms if mark else None,
        "before": mark.before if mark else None,
        "after": mark.after if mark else None,
        "volume": mark.vtt if mark else None,
        "last": mark.last / 100 if mark and mark.last else None,
        "at_ms": mark.at_ms if mark else None,
        "gaps": [wire_gap(gap) for gap in gaps],
    }
