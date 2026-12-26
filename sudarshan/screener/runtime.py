"""Runtime 1 (M9.1, design 2.3, 2.5, S14): the feed link, claims, live 1-minute bars, pauses, and
the ``Source`` the run loop judges from.

``LiveSource`` is registered as ``service.parts["source"]`` (the runner) and ``["engine"]`` (the
engine line). Its job (``run_feed``) does, in one asyncio task:

- at start and at each new day: today's sessions from the calendar (X11), the universes the
  active screens use from the master contract (universe.py, kept in the store), the keys to
  follow (at most ``max_keys``, X10) claimed at the feed in ``full`` mode (a stock that closes by
  auction needs ``vtt`` for its print, X6n), and today's sealed bars restored from the store
  (bar_today holds one trading day: an earlier day's bars are cleared, never restored as today's);
- the feed's frames: ``__health__`` becomes ``clock.Feed`` and the exchange's status, a key's
  frame goes to ``bars.Bars.on_tick`` and is kept as the key's last frame (``ltp``, ``cp``);
  every second ``on_clock`` seals the minutes whose grace is over; sealed bars are written to the
  store on its thread, a batch a tick;
- pauses as the market alerts define them (S14): the feed not heard for 12 s, not connected or
  not live, or silence of the whole socket for over 10 s, inside a session, opens a pause; it is
  closed when the feed is back. The pauses are what ``candles.read`` marks UNVERIFIED with, with
  each key's own gaps: the stretch a key followed again was not followed (bars.follow_from),
  kept in the store with its key (MEDIUM-1).

The days before today are not read here: a plan that needs them has them put in front of today's
day candle from memory (``past``, history/book.py, M9.1 D4), and the 15-minute candles of earlier
days in front of today's candles of 15, 30, 60, 120 and 240 minutes, or the instrument is "Not
checked" with the reason. No smaller candles of earlier days are kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Any, NamedTuple

import httpx

from sudarshan.alerts.market import feedlink as alerts_feedlink
from sudarshan.alerts.market.clock import GAP_S, HEALTH_MAX_AGE_MS, Feed, Market, Pause
from sudarshan.alerts.market.feedlink import (
    HEALTH,
    FeedRefused,
    FeedUnreachable,
    Health,
    parse_health,
)
from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import (
    INDEX_UNDERLYINGS,
    day_key,
    epoch_ms,
    key_day,
    previous_trading_day,
    segment_of,
    sessions_of,
)
from sudarshan.autologin.schedule import IST
from sudarshan.feed.client_auth import auth_headers  # FL1
from sudarshan.tasks import cancel_and_wait

from . import (
    breadth,
    candles,
    chains,
    closes,
    events,
    forward_job,
    moments,
    options,
    record,
    rollover,
    universe,
    unusual,
)
from . import catalog as cat
from . import lists as lists_mod
from .bars import UNFOLLOWED, Bar, Bars, Followed, Sealed
from .candles import day_holds as _day_holds
from .config import MAX_KEYS_CEILING
from .engine import Context, Subject, timeframes
from .history import governor as past_gov
from .history import live as past_live  # M9.1 D4: the days before today
from .history.reader import past_book_of
from .runs import Member
from .scheduler import AFTER_CLOSE_MIN
from .store import OWNER, StoreError, Tx
from .types import (
    AFTER_CLOSE,
    DAY,
    MARKET_CLOSE,
    MINUTE_TFS,
    NEEDS_HISTORY,
    NO_OPTIONS,
    OVER_LIMIT,
    WEEK,
    Plan,
    Series,
    Why,
)

log = logging.getLogger("sudarshan.screener")

CLIENT = "sudarshan-screener"
#: The universe kind of the day's closing record of one underlying (record.py).
RECORD = "record"
#: How many of the contracts the feed quota left out are named, per set.
LEFT_OUT_NAMED = 5
#: The record's futures: every F&O underlying's nearest future not expiring today (record.py
#: ``futures_set``, N6.1). Its name sorts after the index sets', so the feed quota cuts it first.
RECORD_FUTURES = "record_futures"
#: The keys one underlying's monthly legs hold: three strikes, a call and a put each.
MONTHLY_KEYS = 6
#: The most keys the feed lets this client claim (cross-design X10): the screens' limit can be
#: raised to it, and the record's keys never take a claim past it.
FEED_QUOTA = MAX_KEYS_CEILING
TICK_S = 1.0
CLAIM_RENEW_S = 60.0
#: How often the service writes that it is running (S14's seen mark): a restart's pause runs from
#: the last one, so the minutes it never saw are never judged as part of a whole candle.
SEEN_EVERY_MS = 10_000
SEEN = "seen_at"
#: How often today's sessions are asked of the calendar files again, as market alerts ask theirs
#: (switch-on rehearsal S2): a holiday or an extra trading day written while the screener runs.
CALENDAR_EVERY_MS = 30_000
#: Universes rebuilt from the master at start and after this moment of the day (the daily
#: download has landed by then), every day.
MASTER_AT_MIN = 9 * 60
#: An option window placed before the session's first minute is over was placed on the last
#: close, or on a pre-open price: it is placed again this long after the open (09:16), on a
#: price of the session itself (GA7.1).
ANCHOR_AFTER_OPEN_MS = 60_000
#: A window that could not be placed again (the master being downloaded) is tried again after this.
REANCHOR_RETRY_MS = 60_000
#: A watchlist a screen looks at is read again before each of its runs, but not twice within
#: this time: the screens that share a list and a candle close share one read (GA7.2).
LIST_REREAD_MS = 2_000


class FeedLink(alerts_feedlink.FeedLink):
    """The alerts' feed link with this service's client id on its claims."""

    NAME = CLIENT  # FL1: its own token, not the alerts'

    async def put_claims(
        self, keys: dict[str, str], timeout: float = alerts_feedlink.HTTP_TIMEOUT_S
    ) -> dict:
        return await self._call("PUT", f"/claims/{CLIENT}", {"keys": keys}, timeout=timeout)

    async def drop_claims(self) -> dict:
        return await self._call("DELETE", f"/claims/{CLIENT}")


class Anchor(NamedTuple):
    """Where an option window stands: the chain's strikes, the window's outermost two, and when
    it was placed (all prices in paise)."""

    levels: tuple[int, ...]
    low: int
    high: int
    at: int


def list_mark(items: Sequence[Mapping[str, Any]]) -> tuple:
    """What a watchlist holds, whatever its order: the instruments a universe is built from."""
    return tuple(sorted({(str(i["exchange"]).upper(), str(i["symbol"]).upper()) for i in items}))


def universe_of(
    kind_spec: Mapping[str, Any],
    master: universe.Master,
    today: date,
    *,
    lists_dir=None,
    extra: Mapping[str, Any] | None = None,
) -> tuple[list[Member], dict[str, universe.Listing], list[str]]:
    """(members, listings by key, names missing) of one universe spec from the master."""
    kind = kind_spec["kind"]
    cash = master.cash("NSE")
    futures = master.rows("NFO", ["FUT"])
    fno = {row.underlying for row in futures if row.underlying}
    listings = {row.key: row for row in cash.values()} | {row.key: row for row in futures}
    missing: list[str] = []
    if kind == "fno_stocks":
        members = universe.fno_stocks(cash, futures, today)
    elif kind == "fno_futures":
        members = universe.futures_of(futures, today, index=False)
    elif kind == "index_futures":
        members = universe.futures_of(futures, today, index=True)
    elif kind == "indices":
        rows = master.rows("NSE_INDEX")
        listings |= {row.key: row for row in rows}
        members = universe.indices(rows)
    elif kind == chains.BENCH:  # one index a screen's lines read (chains.needs)
        rows = master.rows("NSE_INDEX")
        listings |= {row.key: row for row in rows}
        members = universe.bench(rows, kind_spec["underlying"])
    elif kind == RECORD:  # the day's closing record of one underlying (record.record_set)
        ltp, sessions_to = (extra or {}).get("ltp"), (extra or {}).get("sessions_to")
        rows = master.rows("NFO", ["CE", "PE"])
        listings |= {row.key: row for row in rows}
        picked = (
            record.record_set(rows, futures, kind_spec["underlying"], ltp, today, sessions_to)
            if ltp and sessions_to
            else []
        )
        members = [Member(r.key, r.symbol, r.exchange, r.segment, False) for r in picked]
    elif kind == RECORD_FUTURES:  # NFO's every underlying, BFO's indices (the build-up board's)
        bfo = [r for r in master.rows("BFO", ["FUT"]) if r.underlying in INDEX_UNDERLYINGS]
        listings |= {row.key: row for row in bfo}
        picked = record.futures_set([*futures, *bfo], today)
        members = [Member(r.key, r.symbol, r.exchange, r.segment, False) for r in picked]
    elif kind == chains.MONTHLY:  # the monthly legs an IV rank line reads (chains.needs)
        ltp, sessions_to = (extra or {}).get("ltp"), (extra or {}).get("sessions_to")
        rows = master.rows("NFO", ["CE", "PE"])
        listings |= {row.key: row for row in rows}
        picked = (
            record.monthly_legs(rows, kind_spec["underlying"], ltp, today, sessions_to)
            if ltp and sessions_to
            else []
        )
        members = [Member(r.key, r.symbol, r.exchange, r.segment, False) for r in picked]
    elif kind == "index_list":
        names = (extra or {}).get("names")  # a list the owner gave (lists.py), or the release's
        if names is None:
            names = universe.read_list(kind_spec["id"], lists_dir or universe.LISTS_DIR)
        members, missing = universe.index_list(names, cash, today, fno=fno)
    elif kind == "options":
        ltp = (extra or {}).get("ltp")
        rows = master.rows("NFO", ["CE", "PE"])
        listings |= {row.key: row for row in rows}
        strikes = (extra or {}).get("strikes") or 10
        members = (
            universe.option_window(rows, kind_spec["underlying"], ltp, today, strikes)
            if ltp
            else []
        )
    elif kind == rollover.ROLL:  # two futures of each row a rollover line reads (chains.needs)
        members = universe.roll_futures((extra or {}).get("members") or (), futures, today)
    elif kind == "watchlist":
        items = (extra or {}).get("items") or []
        members, missing = universe.watchlist_members(items, {"NSE": cash}, today, fno=fno)
    else:
        members = []
    return members, listings, missing


class LiveSource:
    """runs.Source over the live bars, plus the engine line's facts and the feed job."""

    def __init__(self, store, feed: FeedLink, master: universe.Master, settings, clock, calendar):
        self.store, self.feed, self.master, self.settings = store, feed, master, settings
        self.clock, self.calendar = clock, calendar
        self.bars = Bars()
        self.market = Market(0, {})
        self._today: date | None = None
        self._universes: dict[str, list[Member]] = {}
        self._listings: dict[str, universe.Listing] = {}
        self._missing: dict[str, list[str]] = {}
        self._last: dict[str, Mapping[str, Any]] = {}
        self._health: Health | None = None
        self._down_since: int | None = None
        self._pauses: list[Pause] = []
        self._open_pause: int | None = None
        #: The store row of the open feed pause (today's pauses are kept for a restart).
        self._open_pause_id: int | None = None
        #: key -> (row id, start) of each key let go today and not followed again: its open gap row.
        self._gap_rows: dict[str, tuple[int, int]] = {}
        self._seen_written = 0
        self.keys: frozenset[str] = frozenset()
        self.claimed_at: float = 0.0
        #: Whether the feed may hold a claim of ours (an earlier run's, until dropped).
        self._held = True
        #: Whether the keys were ever worked out in this process. A restart that finds the master
        #: not ready has not, and must not let go of the claims the stop kept.
        self._keys_known = False
        self.claim_words: str | None = None
        self.master_ready = False
        #: The master download the universes were built on (OpenAlgo's completion time).
        self.built_on: str | None = None
        #: Option windows waiting for their index's first price, by universe name.
        self._waiting: dict[str, Mapping[str, Any]] = {}
        #: The NIFTY lists with no file that were already said in the journal (once a process).
        self._lists_told: set[str] = set()
        #: The NIFTY lists there are, the owner's among them, and those given since the universes
        #: were built (M9.2 D4).
        self.lists = lists_mod.NONE_GIVEN
        self._relist: set[str] = set()
        #: The shares only a list checked after the close looks at: not followed tick by tick, and
        #: the closing candles read for them.
        self._listed: dict[str, Member] = {}
        self.closes = closes.Closes()
        #: Keys the screens follow past the key limit (``max_keys``): not claimed, not judged.
        self._over: frozenset[str] = frozenset()
        self._index_keys: dict[str, str] = {}
        #: When each key's latest frame came (an option window is placed on a price of the session).
        self._heard: dict[str, int] = {}
        #: Each built option window, by universe name (GA7.1).
        self._anchors: dict[str, Anchor] = {}
        #: Each built set of monthly legs, by name: (the index of the strike it was placed on,
        #: every strike of that expiry).
        self._months: dict[str, tuple[int, tuple[int, ...]]] = {}
        self._window_specs: dict[str, Mapping[str, Any]] = {}
        self._reanchor_after = 0
        #: What each watchlist a universe was built from held, and when it was last read (GA7.2).
        self._list_marks: dict[int, tuple] = {}
        self._list_read_at: dict[int, int] = {}
        #: Reads the owner's lists through the bridge; the feed job sets it.
        self.lists_reader: (
            Callable[[Sequence[Mapping[str, Any]]], Awaitable[Mapping[int, Sequence]]] | None
        ) = None
        self.counts_extra = {"reanchored": 0, "lists_reread": 0}
        #: The exchange's sessions from today on, for the event operands (M9.13): built at each
        #: new day from the calendar, never on a run.
        self._ahead: tuple[int, ...] = ()
        #: When today's sessions were last asked of the calendar (``follow_calendar``).
        self._calendar_at = 0
        #: The portfolio's ex-dates (exdates.ExDatesLink, a job of its own reads them); None: none.
        self.ex_dates: Any = None
        #: The days before today (history/book.py), None while they are switched off (M9.1 D4).
        self.past: Callable[[], Any] = lambda: None
        self._master_asked = 0
        self.counts = {"frames": 0, "trades": 0, "sealed": 0, "late": 0}
        #: Each followed underlying's ATM IV at the day's minute closes (chains.IvMarks).
        self.iv_marks = chains.IvMarks()
        #: Each option window's unusual activity last worked out, with what it was asked for.
        self._busy: tuple[tuple[int, int], dict[str, Mapping[str, Any]]] | None = None
        #: Each underlying's two futures a rollover line reads, among the keys followed.
        self._months_of: rollover.Months = {}
        #: The F&O breadth last worked out, with what it was asked for.
        self._breadth: tuple[tuple[int, int], breadth.Breadth] | None = None
        #: The stored days an option rank reads, by underlying, and India VIX's (oldest first),
        #: and each underlying's ATM IV of the session before, for a change over a day candle.
        self.iv_history: dict[str, tuple[float, ...]] = {}
        self.vix_history: tuple[float, ...] = ()
        self.iv_before: dict[str, float] = {}
        #: Each recorded key's open interest of the session before today (oi_daily), and each
        #: underlying's nearest future's on every session recorded before today.
        self.prev_oi: dict[str, int] = {}
        self.oi_history: dict[str, tuple[int, ...]] = {}
        #: The day's closing record: today's instants, which are done, and the record's universes
        #: (followed outside the screens' key limit while its window is open).
        self.instants: record.Instants | None = None
        self.record_book = record.Book()
        self._outside: frozenset[str] = frozenset()
        self._record_open = False
        self.record_words: dict[str, Any] = {}
        #: The record's keys the feed quota left out today, by set (review L2).
        self.record_left_out: dict[str, int] = {}
        #: The first LEFT_OUT_NAMED contracts of each set the quota left out, by set.
        self.record_left_first: dict[str, list[str]] = {}

    # ---- runs.Source --------------------------------------------------------------------------------
    def members(self, universe_spec: Mapping[str, Any]) -> Sequence[Member]:
        return self._universes.get(_uni_key(universe_spec), [])

    def subject(self, member: Member, plan: Plan, boundary: int) -> Subject | Why | None:
        if member.key in self._over:  # cut by the key limit: never "no price yet" (LOW-6)
            return Why(OVER_LIMIT, (self.settings.max_keys,))
        closed = None
        if member.key in self._listed:  # not followed: today is its closing candle (M9.2 D4)
            closed = self.closes.of(member.key, self.market.today)
            if isinstance(closed, Why):
                return closed
        grid = self.market.sessions.get(member.segment)
        days, sizes = past_live.reads_past(plan), past_live.sizes_15(plan)  # M9.1 D4
        past = self.past() if days or sizes else None
        for tf, need in plan.need.items():  # more than today alone can hold (MEDIUM-6)
            most = _day_holds(tf, grid)
            if past is not None and (tf in (DAY, WEEK) or tf in sizes):
                continue
            if most is not None and need > most:
                return Why(NEEDS_HISTORY, (need, str(tf), most))
        frame = self._last.get(member.key)
        if closed is not None:
            frame = None
        elif frame is None and not self.bars.bars(member.key):
            return None
        series: dict[Any, Series] = {}
        for tf in timeframes(plan):  # the run's own timeframe too: it says when one is due
            if closed is not None:
                series[tf] = (
                    closes.candle(closed, grid.start, grid.end, self.market.today)
                    if tf == DAY and grid is not None
                    else Series.of(tf, [])
                )
            elif tf in MINUTE_TFS or tf == DAY:
                series[tf] = candles.read(self.bars, member.key, tf, self.market, boundary)
            else:
                series[tf] = Series.of(tf, [])  # the weeks come with the days before today
        before = closed.cp if closed is not None else paise(frame.get("cp") if frame else None)
        ex_dates = self.ex_dates.of_key(member.key, self.clock()) if self.ex_dates else None
        year = None
        if past is not None and sizes:  # M9.1 D4: the 15-minute candles of earlier days
            own_day, own = series.get(DAY), {tf: series[tf] for tf in sizes}
            found = self._join_15(
                past, member.key, own, own_day, boundary, before, ex_dates, plan.need
            )
            if isinstance(found, Why):
                return found
            series |= found
        if past is not None and days:  # M9.1 D4: the days before today in front of today's candle
            joined = self._join(past, member.key, series.get(DAY), boundary, before, ex_dates)
            if isinstance(joined, Why):
                return joined
            series |= {DAY: joined.days, WEEK: joined.weeks}
            year = None if isinstance(joined.year, Why) else joined.year
        own = self.market.sessions.get(member.segment)
        auction_end = own.end if (member.cas and own is not None) else None
        row = None
        if "greeks" in plan.uses:  # an option strike's own Greeks (M9.10)
            closed = chains.closes_of(self.market.sessions)["fo_close"]
            row = chains.row_greeks(member.symbol, frame, self.clock(), closed)
        if "rollover" in plan.uses:
            row = {**(row or {}), "rollover": self._rollover(member, boundary)}
        if "unusual" in plan.uses:
            row = {**(row or {}), "unusual": self._unusual(member, boundary)}
        if "oi_pctile" in plan.uses:
            row = {**(row or {}), "oi_pctile": self._oi_rank(member, frame, boundary)}
        return Subject(
            member.symbol,
            series,
            cp=before,
            year=year,
            auction_end=auction_end,
            printed=member.cas
            and (closed is not None or self.bars.printed(member.key, self.market.today)),
            expiry=events.contract_expiry(member.symbol, member.segment),
            ex_dates=ex_dates,
            underlying=chains.underlying_of(member.symbol, member.segment),
            prev_oi=self.prev_oi.get(member.key)
            if session_of(boundary) == self.market.today
            else None,
            row=row,
            moments=lambda window: self._moments(member.key, window, boundary),
        )

    def _moments(self, key: str, window: tuple, boundary: int):
        """What ``key`` stood at the two ends of a stretch of today, up to ``boundary``."""
        return moments.pair(self.bars, key, window, boundary, self.market)

    def _rollover(self, member: Member, boundary: int):
        """How much of the row's underlying's open interest is in next month's future (M9.9)."""
        session = session_of(boundary)
        return rollover.answer(
            self._months_of.get(chains.underlying_of(member.symbol, member.segment), ()),
            boundary, bars=self.bars, market=self.market, frames=self._last,
            prev_oi=self.prev_oi if session == self.market.today else {},
            days=self._ahead if self._ahead[:1] == (session,) else (),
            over=self._over, limit=self.settings.max_keys,
        )  # fmt: skip

    def _oi_rank(self, member: Member, frame: Mapping[str, Any] | None, boundary: int):
        """Where a future's open interest stands among the days recorded of its underlying's
        nearest future (M9.9, the day's closing record)."""
        now = moments.oi_at(
            self.bars, member.key, boundary, self.market, frame, self.prev_oi.get(member.key)
        )
        if isinstance(now, Why):
            return now
        under = chains.underlying_of(member.symbol, member.segment)
        return options.percentile(self.oi_history.get(under, ()), now)

    def _unusual(self, member: Member, boundary: int):
        """How many times its usual pace an option strike traded just now (M9.11): its whole window
        is worked out once a run, since each strike is held against the ones beside it."""
        under = chains.underlying_of(member.symbol, member.segment)
        asked = (boundary, self.clock() // 60_000)
        if self._busy is None or self._busy[0] != asked:
            self._busy = (asked, {})
        found = self._busy[1]
        if under not in found:
            rows = self.windows().get(under, ())
            found[under] = unusual.of_window(rows, boundary, self.bars, self.market)
        return found[under].get(member.key, Why(NO_OPTIONS, (under,)))

    def context(self, boundary: int, session: int) -> Context:
        days = self._ahead if self._ahead[:1] == (session,) else ()
        index_keys = self.index_keys()
        windows, monthlies = self.windows(), self.windows(chains.MONTHLY)
        view = None
        if windows or monthlies or chains.VIX in index_keys:
            view = chains.view(
                windows, index_keys, self._last, at=self.clock(), boundary=boundary,
                marks=self.iv_marks, iv_history=self.iv_history, iv_before=self.iv_before,
                vix_history=self.vix_history, monthlies=monthlies,
                moments=lambda key, window: self._moments(key, window, boundary),
                **chains.closes_of(self.market.sessions),
            )  # fmt: skip
        return Context(
            boundary, session, self.market.previous, opens=self._opens,
            bench=chains.bench(index_keys, lambda key, tf: self._candles(key, tf, boundary)),
            options=view, trading_days=days, breadth=lambda what: self.breadth(boundary).share(what),
        )  # fmt: skip

    # ---- the F&O breadth (M9.9) -------------------------------------------------------------------
    def breadth(self, at: int) -> breadth.Breadth:
        """How the F&O stocks stand at the minute's close ``at``, from what the screens follow;
        worked out once a minute for each moment asked (a closing print may still move it)."""
        asked = (at, self.clock() // 60_000)
        if self._breadth is None or self._breadth[0] != asked:
            found = breadth.read(
                self.bars, self.market, self._last, at,
                stocks=self._universes.get("fno_stocks"),
                futures=self._universes.get("fno_futures"),
                prev_oi=self.prev_oi if session_of(at) == self.market.today else {},
            )  # fmt: skip
            self._breadth = (asked, found)
        return self._breadth[1]

    def breadth_now(self, now: int) -> breadth.Breadth | None:
        """The breadth at the last closed minute of the cash session, for the page's line."""
        at = breadth.moment_of(self.market.sessions.get("NSE_EQ"), now)
        return self.breadth(at) if at is not None else None

    def _candles(self, key: str, tf, boundary: int) -> Series | None:
        past = self.past() if tf in (DAY, WEEK) else None  # M9.1 D4
        if past is not None:
            joined = self._join(past, key, None, boundary, None, None)
            if isinstance(joined, Why):
                return None
            return joined.days if tf == DAY else joined.weeks
        if tf in MINUTE_TFS or tf == DAY:
            own = candles.read(self.bars, key, tf, self.market, boundary)
            past = self.past() if tf in past_live.TFS else None
            if past is None:
                return own
            found = self._join_15(past, key, {tf: own}, None, boundary, None, None, {})
            return own if isinstance(found, Why) else found[tf]
        return None  # weeks need the days before today

    def _join(self, past, key: str, day: Series | None, boundary: int, cp, ex_dates):
        """M9.1 D4: ``history.live.join`` with today's own day candle."""
        if day is None:
            day = candles.read(self.bars, key, DAY, self.market, boundary)
        return past_live.join(past, key, day, self.market, self._ahead, boundary, cp, ex_dates)

    def _join_15(self, past, key: str, own, day: Series | None, boundary: int, cp, ex_dates, needs):
        """M9.1 D4: ``history.live.join_15`` with today's own candles."""
        if day is None:
            day = candles.read(self.bars, key, DAY, self.market, boundary)
        grid = self.market.sessions.get(segment_of(key))
        return past_live.join_15(
            past, key, own, day, self.market, self._ahead, boundary, cp, ex_dates,
            needs=needs, holds=lambda tf: _day_holds(tf, grid),
        )  # fmt: skip

    def followed(self) -> list[Member]:
        """Every member of the universes in use, once (whose past days are kept, M9.1 D4), but
        those only a list checked after the close looks at (``listed``)."""
        found = {m.key: m for members in self._universes.values() for m in members}
        return [m for key, m in found.items() if key not in self._listed]

    # ---- a NIFTY 100, 200 or 500 (M9.2 D4) ----------------------------------------------------------
    def listed(self) -> list[Member]:
        """The shares only a list checked after the close looks at: not followed tick by tick."""
        return list(self._listed.values())

    def list_given(self, list_id: str) -> None:
        """The owner gave the list's file: a universe built on the one before is built again."""
        self._relist.add(_uni_key({"kind": "index_list", "id": list_id}))

    def _lacks_closes(self, universe_spec: Mapping[str, Any]) -> list[str]:
        """The shares of a screen's list whose day its closing candle says."""
        if not _after_the_close(universe_spec):
            return []
        return [m.key for m in self.members(universe_spec) if m.key in self._listed]

    def waits_for_closes(self, universe_spec: Mapping[str, Any], now: int) -> bool:
        """Whether a run on that universe should wait: today's closing candles of its shares did
        not come and are asked for again (closes.py)."""
        keys = self._lacks_closes(universe_spec)
        return bool(keys) and self.closes.waits(keys, self.market.today, now)

    # ---- the index and the option chains a screen's lines read (N3.1) ------------------------------
    def windows(self, of: str = "options") -> dict[str, list[universe.Listing]]:
        """Each followed option window's listings, by underlying (keys past the limit left out);
        ``of`` ``chains.MONTHLY``: each underlying's monthly legs, which the ranks read."""
        out: dict[str, list[universe.Listing]] = {}
        for name, members in self._universes.items():
            kind, _, under = name.partition(":")
            if kind == of and under:
                out[under] = [
                    self._listings[m.key]
                    for m in members
                    if m.key in self._listings and m.key not in self._over
                ]
        return out

    def index_keys(self) -> dict[str, str]:
        """Index symbol -> key of each index followed for a line, and of each window's index."""
        out = {
            m.symbol: m.key
            for name, members in self._universes.items()
            if name.startswith(chains.BENCH + ":")
            for m in members
        }
        for name in [*self._universes, *self._waiting]:
            kind, _, under = name.partition(":")
            if kind in ("options", chains.MONTHLY) and under and under not in out:
                key = self._index_key(under)
                if key is not None:
                    out[under] = key
        return out

    def _opens(self, session: int) -> int | None:
        found = self.market.sessions.get("NSE_EQ")
        return found.start if found is not None and found.key == session else None

    def prices(self, member: Member) -> tuple[int | None, int | None]:
        if member.key in self._listed:
            closed = self.closes.of(member.key, self.market.today)
            return (None, None) if isinstance(closed, Why) else (closed.c, closed.cp)
        frame = self._last.get(member.key)
        if not frame:
            return None, None
        return paise(frame.get("ltp")), paise(frame.get("cp"))

    def printed(self, member: Member) -> bool:
        return self.bars.printed(member.key, self.market.today)

    def printed_at(self, member: Member) -> int | None:
        return self.bars.printed_at(member.key, self.market.today)

    def follows(self, member: Member) -> bool:
        """Whether the screener follows the instrument: one cut by the key limit is never claimed,
        so it can never print here and no screen waits for it (review N9)."""
        return member.key not in self._over and member.key not in self._listed

    # ---- a preview (6.3): the screen judged now on the last closed candle, nothing saved -----------------
    async def preview(self, plan: Plan, stored: Mapping[str, Any], now: int) -> dict[str, Any]:
        from . import runs, scheduler, screen_ops, words

        tf = plan.tf if isinstance(plan.tf, int) else 0
        screen = scheduler.Screen(
            0,
            0,
            plan.on,
            tf,
            screen_ops.SEGMENTS_OF.get(stored["universe"]["kind"], frozenset({"NSE_EQ"})),
        )
        closed = [b for b in scheduler.boundaries(screen, self.market.sessions) if b.at <= now]
        empty = {"count": 0, "first": [], "not_checked": {"count": 0, "reasons": []}}
        if not closed:
            waits = (
                "This screen checks the finished day, so its preview waits for the close."
                if plan.on in (MARKET_CLOSE, AFTER_CLOSE)
                else "No candle has closed yet today; the preview waits for the first."
            )
            return {"label": waits, **empty}
        boundary = closed[-1]
        members = list(self.members(stored["universe"]))
        if not members and _uni_key(stored["universe"]) not in self._universes:
            return {"label": words.NOT_LOADED + "; save the screen to load them.", **empty}
        if not members:
            return {"label": "This universe has no instruments today.", **empty}
        judged = await runs.evaluate(
            plan, members, self, self.context(boundary.end, self.market.today)
        )
        hits = runs.ranked_hits(judged, (stored.get("rank") or {}).get("order", "desc"))
        changes = [
            {
                "key": j.member.key,
                "symbol": j.member.symbol,
                "exchange": j.member.exchange,
                "change": "in",
                "rank": i,
            }
            for i, j in enumerate(hits)
        ]
        values = {j.member.key: runs.hit_values(j) for j in judged if j.outcome.kind == "hit"}
        groups = runs.judged_groups(judged)  # grouped by reason, as a run keeps them (GA7.4)
        if groups:
            values[runs.NOT_CHECKED_KEY] = {"groups": groups}
        rows, not_checked = screen_ops.result_rows(
            stored, stored.get("name", ""), None, changes, values, [], now
        )
        return {
            "label": f"Preview on the {words.hm(boundary.start)} to {words.hm(boundary.end)} candle, not saved",
            "count": len(rows),
            "first": rows[:25],
            "not_checked": not_checked,
        }

    # ---- the engine line ------------------------------------------------------------------------------
    def engine_facts(self, now: int) -> dict[str, Any]:
        trading = any(s.start <= now < s.end for s in self.market.sessions.values())
        feed, since = self._feed_words(now)
        total = len(self.keys)
        without = sum(1 for key in self.keys if key not in self._last)
        return {
            "master_ready": self.master_ready or not trading,
            "trading": trading,
            "feed": feed,
            "feed_since": since,
            "loading": 0,
            "total": total,
            "without_prices": without,
        }

    def _feed_words(self, now: int) -> tuple[str, int | None]:
        health = self._health
        if health is None:
            return "silent", None
        if now - health.heard_at > HEALTH_MAX_AGE_MS:
            return "silent", health.heard_at
        if health.state in ("token_rejected", "no_token", "stopped"):
            return health.state, None
        if health.state != "connected" or not health.live:
            return "reconnecting", self._down_since
        if health.message_age_s is not None and health.message_age_s > GAP_S:
            return "reconnecting", self._down_since
        return "ok", None

    def status(self) -> dict[str, Any]:
        return {
            "keys": len(self.keys),
            "with_prices": sum(1 for k in self.keys if k in self._last),
            "universes": {name: len(members) for name, members in self._universes.items()},
            "missing": {name: len(names) for name, names in self._missing.items() if names},
            "feed": self._feed_words(self.clock())[0],
            "pauses": len(self._pauses) + (1 if self._open_pause is not None else 0),
            "claims": self.claim_words or "ok",
            **self.counts,
            **self.counts_extra,
        }

    # ---- the day --------------------------------------------------------------------------------------
    def _rebuild_market(self, now: int) -> None:
        feed = (
            Feed(self._health.state, self._health.live, self._health.heard_at)
            if self._health
            else Feed()
        )
        pauses = tuple(self._pauses)
        if self._open_pause is not None:
            pauses += (Pause(self._open_pause, None, "feed"),)
        auction = frozenset(m.key for members in self._universes.values() for m in members if m.cas)
        self.market = Market(
            day_key(self._today) if self._today else 0,
            self.market.sessions,
            self.market.previous,
            self._health.status if self._health else {},
            feed,
            pauses,
            self.settings.replay,
            auction,
        )

    def new_day(self, now: int) -> bool:
        day = datetime.fromtimestamp(now / 1000, IST).date()
        if day == self._today:
            return False
        self._today = day
        trading = self.calendar.is_trading_day(day)
        sessions = sessions_of(
            day, trading_day=trading, window=events.day_window(self.calendar, day)
        )
        previous = previous_trading_day(day, self.calendar.is_trading_day)
        self.market = Market(day_key(day), sessions, day_key(previous) if previous else 0)
        self._ahead = events.ahead(day, self.calendar.is_trading_day)
        self._calendar_at = now
        self._pauses, self._open_pause, self._open_pause_id, self._last = [], None, None, {}
        self._heard = {}
        self.iv_marks.clear()
        self._gap_rows = {}
        self._rebuild_market(now)
        self._restore(now)
        self._restore_pauses(now)
        # today's record is read by read_record, which the feed job awaits next (review L1)
        self.instants, self.record_left_out, self.record_left_first = None, {}, {}
        self.prev_oi, self.iv_history, self.vix_history, self.iv_before = {}, {}, (), {}
        self.oi_history = {}
        return True

    def follow_calendar(self, now: int) -> bool:
        """Today's sessions asked of the calendar files again, at most every CALENDAR_EVERY_MS, as
        market alerts ask theirs (switch-on rehearsal S2, v0.24.0): a holiday or an extra trading
        day written in those files while the screener ran moved its schedule but not this price
        gate, which kept the sessions of the day's start, so no trade was counted and the line
        said "Market closed" until a restart. True when today's sessions or the trading day before
        changed: the market is rebuilt with them (the feed job then reads the record's instants
        again)."""
        day = self._today
        if day is None or now - self._calendar_at < CALENDAR_EVERY_MS:
            return False
        self._calendar_at = now
        sessions = sessions_of(
            day, trading_day=self.calendar.is_trading_day(day),
            window=events.day_window(self.calendar, day),
        )  # fmt: skip
        before = previous_trading_day(day, self.calendar.is_trading_day)
        previous = day_key(before) if before else 0
        if sessions == self.market.sessions and previous == self.market.previous:
            return False
        log.info("the trading calendar changed; today's sessions were read again")
        self.market = self.market._replace(sessions=sessions, previous=previous)
        self._ahead = events.ahead(day, self.calendar.is_trading_day)
        self._rebuild_market(now)
        return True

    # ---- the day's closing record (M9.25: record.py) -----------------------------------------------
    async def read_record(self) -> None:
        """Today's instants, which of them the store already holds (a restart after one), and what
        a run reads from the record: yesterday's OI, the IV days before today, India VIX's. The
        feed job awaits it after ``new_day``, on the store thread, so the screener's loop runs on
        while it reads (v0.20.0 server review L1); until it has, nothing of the record is due."""
        today, previous = self.market.today, self.market.previous
        instants = record.instants(self.market.sessions)

        def read(tx: Tx):
            facts = tx.record_facts()
            days = {u: tx.daily("iv_daily", u, 400) for u in record.UNDERLYINGS}
            return (
                facts, tx.oi_of_session(previous) if previous else {}, days, tx.oi_near(today)
            )  # fmt: skip

        try:
            facts, prev_oi, days, near = await self.store.aread(OWNER, read)
        except StoreError:
            log.exception("the day's closing record could not be read")
            facts, prev_oi, days, near = {}, {}, {}, {}
        if self.market.today != today:  # a later day began meanwhile: it reads its own
            return
        done = [
            w
            for w, k in (("iv", "last_iv_session"), ("oi", "last_oi_session"))
            if facts.get(k) == today
        ]
        self.record_book.start(today, done)
        self.record_words = dict(facts)
        before = {u: [r for r in rows if r["session"] < today] for u, rows in days.items()}
        self.prev_oi, self.oi_history = prev_oi, near
        self.iv_history = {u: _series(rows, "atm_iv") for u, rows in before.items()}
        self.vix_history = _series(before.get(record.UNDERLYINGS[0], []), "vix")
        self.iv_before = {
            u: float(rows[0]["near_iv"])
            for u, rows in before.items()
            if rows and rows[0]["session"] == previous and rows[0]["near_iv"] is not None
        }
        self.instants = instants

    def record_specs(self, now: int) -> list[dict[str, str]]:
        """While the record's window is open (15:10 to a minute after the OI instant): the two
        indices, India VIX, each underlying's record set and every F&O underlying's nearest
        future not expiring today (N6.1)."""
        inst = self.instants
        if inst is None or not inst.claim_from <= now < inst.claim_until:
            return []
        names = (*record.UNDERLYINGS, chains.VIX)
        return [
            *(chains.bench_spec(n) for n in names),
            *({"kind": RECORD, "underlying": u} for u in record.UNDERLYINGS),
            {"kind": RECORD_FUTURES},
        ]

    def outside_specs(self, now: int) -> list[dict[str, str]]:
        """What is followed outside the screens' key limit: the record's (``record_specs``), and
        NIFTY 50 while past days are kept, the index each entry is measured against (M9.20 D4)."""
        bench = [chains.bench_spec("NIFTY")] if self.past() is not None else []
        return [*self.record_specs(now), *bench]

    def bench_level(self, now: int) -> int | None:
        """M9.20 D4: NIFTY 50's level at a check, in paise; None when its price is not current."""
        key = self._index_key("NIFTY") if self.past() is not None else None
        frame = self._last.get(key) if key is not None else None
        if frame is None or now - self._heard.get(key, 0) > chains.STALE_MS:
            return None
        return paise(frame.get("ltp"))

    def record_moved(self, now: int) -> bool:
        """Whether the record's window opened or closed since the universes were last built."""
        return bool(self.record_specs(now)) != self._record_open

    def sessions_to(self, expiry: date) -> int:
        """Trading days after today up to ``expiry`` (the monthly rule's "sessions away")."""
        if self._today is None or expiry <= self._today:
            return 0
        days, cur = 0, self._today
        while cur < expiry and days < 40:
            cur = date.fromordinal(cur.toordinal() + 1)
            days += bool(self.calendar.is_trading_day(cur))
        return days

    async def record_tick(self, now: int) -> None:
        """The IV instant and the OI instant, each once a day, in one write each, awaited on the
        store thread (v0.20.0 server review L1). The feed job calls it at each of its ticks."""
        inst = self.instants
        if inst is None:
            return
        for what, at, measure in (
            ("iv", inst.iv_at, self._record_iv),
            ("oi", inst.oi_at, self._record_oi),
        ):
            due = self.record_book.due(what, at, now)
            if due == "now":
                await measure(inst, now)
            elif due == record.NOT_RUNNING:
                log.warning(
                    "the screener was not running at %s: today's %s record stays empty",
                    _hms(at),
                    what.upper(),
                )

    async def _record_iv(self, inst: record.Instants, now: int) -> None:
        index_keys, session = self.index_keys(), self.market.today
        rows = []
        for u in record.UNDERLYINGS:
            members = self._universes.get(f"{RECORD}:{u}", [])
            listings = [self._listings[m.key] for m in members if m.key in self._listings]
            spot = chains.spot_of(index_keys, self._last, u)
            found = record.measure_iv(
                u, listings, self._last, spot, now, self._today, self.sessions_to
            )
            rows.append({**found, "session": session})
        try:
            self.record_words = await self.store.awrite(
                OWNER, lambda tx: (tx.daily_put("iv_daily", rows), tx.record_facts())[1]
            )
        except StoreError:
            log.exception("today's IV record could not be written")
            return
        log.info("recorded today's IV of %s", ", ".join(r["underlying"] for r in rows))

    async def _record_oi(self, inst: record.Instants, now: int) -> None:
        session = self.market.today
        listings = [self._listings[k] for k in sorted(self.keys) if k in self._listings]
        rows = [
            {**r, "session": session}
            for r in record.measure_oi(listings, self._last, inst, self._today)
        ]
        vix = record.vix_close(self._last.get(self.index_keys().get(chains.VIX, "")), inst)
        near = {  # each underlying's nearest future, whether or not a screen follows it too
            m.key: chains.underlying_of(m.symbol, m.segment)
            for m in self._universes.get(RECORD_FUTURES, ())
        }

        since = record.near_since(self._listings[key] for key in near if key in self._listings)

        def write(tx: Tx) -> dict[str, Any]:
            tx.oi_near_fill(near, session, since)
            tx.daily_put("oi_daily", rows + record.near_rows(rows, near))
            tx.vix_put(session, vix)
            tx.record_prune(now)
            return tx.record_facts()

        try:
            self.record_words = await self.store.awrite(OWNER, write)
        except StoreError:
            log.exception("today's open interest record could not be written")
            return
        log.info("recorded the closing open interest of %d contracts", len(rows))

    def record_status(self) -> dict[str, Any]:
        """/health's ``record`` part: the newest sessions recorded, today's misses by code, and
        the record's keys the feed quota left out today, by set."""
        return {
            **self.record_words,
            "missed": self.record_book.missed(),
            "left_out": dict(self.record_left_out),
            "left_out_first": {k: list(v) for k, v in self.record_left_first.items()},
        }

    def _note_left_out(
        self, left_out: dict[str, int], first: dict[str, list[str]] | None = None
    ) -> None:
        """The journal says, once per change, which of the record's sets the feed quota cut and how
        to make room; /health shows the last such cut until the day ends."""
        if left_out == self.record_left_out:
            return
        self.record_left_first = first = dict(first or {})
        if left_out:
            named = "; ".join(f"{label}: {', '.join(first[label])}" for label in sorted(first))
            log.warning(
                "the screener's feed quota of %d left out %d of the day's record's keys (%s%s): "
                "those figures stay empty today. Lower SUDARSHAN_SCREENER_MAX_KEYS by at least %d "
                "in /etc/sudarshan/screener.env to make room",
                FEED_QUOTA,
                sum(left_out.values()),
                ", ".join(f"{label} {count}" for label, count in sorted(left_out.items())),
                f"; the first left out, {named}" if named else "",
                sum(left_out.values()),
            )
        elif self.record_left_out:
            log.info("the day's record's keys all fit in the screener's feed quota again")
        self.record_left_out = left_out

    def _restore_pauses(self, now: int) -> None:
        """Today's pauses after a start (release review MEDIUM-5, S14): the feed pauses an earlier
        run recorded (one it left open ends at its last seen mark), then a "service" pause from
        that mark to now, inside today's sessions. A candle that holds the minutes the service
        never saw is then "Not checked", never judged on the minutes before the stop. A pause
        that names a key is that key's gap (MEDIUM-1) and goes back to the bars."""
        sessions = list(self.market.sessions.values())
        session = self.market.today
        gaps: list[tuple[str, Pause]] = []
        let_go: dict[str, tuple[int, int]] = {}

        def read(tx: Tx) -> list[Pause]:
            raw = tx.meta_get(SEEN)
            seen = int(raw) if raw and raw.isdigit() else None
            kept: list[Pause] = []
            gaps.clear()
            let_go.clear()
            for row in tx.pauses(session):
                end = row["end"]
                if end is None and row.get("key"):  # a key let go and not back yet: still let go
                    let_go[row["key"]] = (row["id"], row["start"])
                    continue
                if end is None:
                    end = max(row["start"], seen or row["start"])
                    tx.pause_close(row["id"], end)
                if row.get("key"):
                    if end > row["start"]:  # an empty one was a stretch that was no gap
                        gaps.append((row["key"], Pause(row["start"], end, row["why"])))
                else:
                    kept.append(Pause(row["start"], end, row["why"]))
            if seen is not None and sessions and now - seen > GAP_S * 1000:
                start = max(seen, min(s.start for s in sessions))
                end = min(now, max(s.end for s in sessions))
                if end - start > GAP_S * 1000:
                    tx.pause_close(tx.pause_open(session, start, "service"), end)
                    kept.append(Pause(start, end, "service"))
                    log.warning(
                        "the screener was not running from %s to %s: candles that hold that "
                        "time are not checked",
                        _hms(start),
                        _hms(end),
                    )
            return kept

        try:
            self._pauses = self.store.write(OWNER, read)
            self.bars.restore_gaps(gaps)
            self.bars.restore_let_go({key: start for key, (_, start) in let_go.items()})
            self._gap_rows = dict(let_go)
        except StoreError:
            log.exception("today's pauses could not be read back")
        self._rebuild_market(now)

    def mark_seen(self, now: int) -> None:
        """The seen mark, every SEEN_EVERY_MS: the moment a later start's pause runs from."""
        if now - self._seen_written < SEEN_EVERY_MS:
            return
        self._seen_written = now
        try:
            self.store.write(OWNER, lambda tx: tx.meta_set(SEEN, str(now), now))
        except StoreError:
            log.exception("the screener's seen mark could not be written")

    async def amark_seen(self, now: int) -> None:
        """``mark_seen`` for the feed job: the write is awaited on the store thread, so the loop
        runs on while it waits behind the minute's bars (review v0.21.0, server L6)."""
        if now - self._seen_written < SEEN_EVERY_MS:
            return
        self._seen_written = now
        try:
            await self.store.awrite(OWNER, lambda tx: tx.meta_set(SEEN, str(now), now))
        except StoreError:
            log.exception("the screener's seen mark could not be written")

    def _restore(self, now: int) -> None:
        """Today's sealed bars from the store, and nothing older (BLOCKER-1): bar_today holds one
        trading day, so every bar that starts before today's midnight (IST) is cleared in the
        same transaction, and the bars in memory start again from today's alone, whatever was
        held before (a process that runs through midnight). The entries of earlier days not
        measured yet are measured first, from the bars about to go (M9.20)."""
        since = epoch_ms(self._today, 0) if self._today is not None else 0
        today = day_key(self._today) if self._today is not None else 0

        def roll(tx: Tx) -> tuple[int, list]:
            raw = tx.meta_get(SEEN)
            seen = int(raw) if raw and raw.isdigit() else None
            forward_job.measure_before(tx, today, self.calendar, now, seen)
            return tx.bars_clear(before=since), tx.bars(since=since)

        try:
            cleared, rows = self.store.write(OWNER, roll)
        except StoreError:
            cleared, rows = 0, []
        kept: list[Sealed] = []
        sums: dict[str, int] = {}
        for r in rows:  # by key, oldest first
            sums[r["key"]] = sums.get(r["key"], 0) + r["v"]
            # the running volume through the bar (HIGH-1); a row from before schema 2 has none,
            # and the sum of the day's bars so far is the nearest figure (it lacks the pre-open)
            cum = r["cum"] if r.get("cum") is not None else sums[r["key"]]
            until = r["last_trade"] if r.get("last_trade") is not None else r["start"]
            bar = Bar(r["start"], r["o"], r["h"], r["l"], r["c"], r["v"], r["oi"] if r["oi"] is not None else -1, r["atp"] or 0, r["flags"], until)  # fmt: skip
            kept.append(Sealed(r["key"], bar, cum))
        # keys the store holds no bar of take their first frame from now on as their baseline
        # (a mid-session start never counts the volume before it into a bar)
        self.bars.restore(self.market.today, kept, since=now)
        if cleared:
            log.info("cleared %d sealed bars of earlier days from the store", cleared)
        if kept:
            log.info("restored %d sealed bars of today from the store", len(kept))

    def _master_whole(self) -> str | None:
        """When OpenAlgo's last master download completed, or None if it keeps no record. Raises
        MasterUnavailable while a download runs or the symbol table is empty (OpenAlgo empties it
        before it fills it again): a universe built then would not be whole (HIGH-3)."""
        download = self.master.download() if hasattr(self.master, "download") else None
        if download is not None and download[0] == "downloading":
            raise universe.MasterUnavailable
        if not self.master.ready():
            raise universe.MasterUnavailable
        return download[1] if download is not None else None

    def master_changed(self, now: int) -> bool:
        """Whether OpenAlgo has finished a master download since the universes were built (it
        downloads after the morning login, and again when the owner asks); asked at most once a
        minute."""
        if now - self._master_asked < 60_000 or not self.master_ready:
            return False
        self._master_asked = now
        download = self.master.download() if hasattr(self.master, "download") else None
        return download is not None and download[0] == "success" and download[1] != self.built_on

    def refresh_universes(
        self,
        specs: Sequence[Mapping[str, Any]],
        now: int,
        *,
        reuse: bool = False,
        lists: Mapping[int, Sequence[Mapping[str, Any]]] | None = None,
        rebuild: frozenset[str] | set[str] = frozenset(),
        outside: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """The universes the active screens use, from the master; the keys to follow.

        ``outside`` are followed past the key limit: the day's closing record (``record_specs``),
        whose keys the screener's feed quota holds beside the screens' (M9.25), and the index the
        entries are measured against (``outside_specs``).

        A full rebuild (the day, the master) reads every universe again; while the master is being
        downloaded or is empty, the universes already built stay as they are and the master
        counts as not ready, so the feed job tries again. ``reuse`` follows a change of screens
        (HIGH-2): a universe already built today is kept as it is, only a new one is read from the
        master, and one no active screen uses any more is let go, so the keys shrink with the
        screens.

        ``lists`` are the items of the owner's OpenAlgo lists a watchlist universe names (the feed
        job reads them through the bridge). An option window waits, not built, until its index's
        price has come: the index is followed for it, and ``window_due`` says when to build it
        (MEDIUM-7).

        ``rebuild`` names universes to read again although they are built (with ``reuse``): an
        option window to place again (GA7.1; the windows ``stale_windows`` names are added here),
        a watchlist whose items changed (GA7.2). One that cannot be read again now (the master
        being downloaded, no price) stays as it was built: placing again never empties it."""
        if self._today is None:
            return
        wanted: dict[str, Mapping[str, Any]] = {}
        for kind_spec in specs:
            wanted.setdefault(_uni_key(kind_spec), kind_spec)
        outside_names = {_uni_key(s) for s in outside} - set(wanted)
        for kind_spec in outside:
            wanted.setdefault(_uni_key(kind_spec), kind_spec)
        self._outside = frozenset(outside_names)
        self._record_open = any(s["kind"] in (RECORD, RECORD_FUTURES) for s in outside)
        moved = set(rebuild) | self.stale_windows(now) | self._relist
        again = moved & set(self._universes) if reuse else set()
        again |= {  # a list read again moves the futures its rollover line reads
            n for n, s in wanted.items() if s["kind"] == rollover.ROLL and s["id"] in again
        } & set(self._universes)
        found = {
            n: self._universes[n]
            for n in wanted
            if reuse and n in self._universes and n not in again
        }
        listings = dict(self._listings) if reuse else {}
        built: dict[str, list[Member]] = {}
        waiting: dict[str, Mapping[str, Any]] = {}
        todo = [s for n, s in wanted.items() if n not in found]
        built_ok = True  # false only when the master could not be read for a universe
        if todo:
            try:
                built_on = self._master_whole()
                for kind_spec in todo:
                    name = _uni_key(kind_spec)
                    extra: dict[str, Any] = {}
                    if kind_spec["kind"] in ("options", RECORD, chains.MONTHLY):
                        frame = self._index_frame(kind_spec["underlying"])
                        if not (frame and frame.get("ltp")):
                            waiting[name] = kind_spec  # built once the index's price comes
                            continue
                        extra["ltp"] = int(round(frame["ltp"] * 100))
                        extra["strikes"] = self.settings.option_strikes
                        extra["sessions_to"] = self.sessions_to
                    elif kind_spec["kind"] == "watchlist":
                        items = (lists or {}).get(int(kind_spec["list_id"]))
                        if items is None:
                            continue  # the list could not be read: not loaded, never empty
                        extra["items"] = items
                    elif kind_spec["kind"] == "index_list":
                        extra["names"] = self.lists.kept_names(kind_spec["id"])
                    elif kind_spec["kind"] == rollover.ROLL:  # its screen's rows, built before it
                        of = kind_spec["id"]
                        if of not in found and of not in built:
                            continue
                        extra["members"] = built[of] if of in built else found[of]
                    try:
                        members, rows, missing = universe_of(
                            kind_spec, self.master, self._today, extra=extra
                        )
                    except universe.ListMissing as exc:
                        # that list's own lack: its screen is not checked, every other universe
                        # is built all the same (it used to read as "the master is not ready"
                        # and stop every screen)
                        if name not in self._lists_told:
                            self._lists_told.add(name)
                            log.error(
                                "%s has no list of stocks in this release (%s is missing): the "
                                "screens that look at it are not checked; every other screen is",
                                cat.INDEX_LISTS.get(exc.list_id, (exc.list_id,))[0], exc,
                            )  # fmt: skip
                        continue
                    built[name], self._missing[name] = members, missing
                    listings |= rows
                    if kind_spec["kind"] == "options":
                        self._anchor(name, kind_spec, members, rows, now)
                    elif kind_spec["kind"] == chains.MONTHLY:
                        self._month_placed(name, kind_spec, members, rows, extra["ltp"])
                    elif kind_spec["kind"] == "watchlist":
                        self._list_marks[int(kind_spec["list_id"])] = list_mark(extra["items"])
                    if missing:
                        log.warning(
                            "%d names of %s are not in the master contract: %s",
                            len(missing),
                            name,
                            ", ".join(missing[:5]),
                        )
                self.master_ready, self.built_on = True, built_on
            except (universe.MasterUnavailable, FileNotFoundError) as exc:
                log.warning("universes could not be built: %s", exc)
                self.master_ready = built_ok = False
                if not reuse:
                    return
                built = {}  # the new universes wait for the master; the keys still follow
        kept = [n for n in again if n in wanted and n not in built]
        if kept:  # not read again this time: as it was built, and asked again in a while
            found |= {n: self._universes[n] for n in kept}
            waiting = {n: s for n, s in waiting.items() if n not in kept}
            self._reanchor_after = now + REANCHOR_RETRY_MS
        found |= built
        self._relist -= set(built)
        self._universes, self._listings = found, listings
        self._months_of = rollover.followed(found, chains.underlying_of)
        self._waiting = waiting
        self._anchors = {n: a for n, a in self._anchors.items() if n in found}
        self._months = {n: m for n, m in self._months.items() if n in found}
        self._window_specs = {n: s for n, s in wanted.items() if n in self._anchors}
        keys: list[str] = []
        seen: set[str] = set()
        for name, spec in wanted.items():  # an option window's index first: its price places it
            placed_on_index = spec["kind"] in ("options", chains.MONTHLY)
            index_key = self._index_key(spec["underlying"]) if placed_on_index else None
            if name not in outside_names and index_key is not None and index_key not in seen:
                seen.add(index_key)
                keys.append(index_key)
        closed = {n for n, s in wanted.items() if _after_the_close(s)}  # M9.2 D4: not followed
        for name, members in found.items():
            for member in members if name not in outside_names and name not in closed else ():
                if member.key not in seen:
                    seen.add(member.key)
                    keys.append(member.key)
        self._over = frozenset(keys[self.settings.max_keys :])
        if len(keys) > self.settings.max_keys:
            log.warning(
                "the screens follow %d keys; only the first %d are claimed (the limit)",
                len(keys),
                self.settings.max_keys,
            )
            keys = keys[: self.settings.max_keys]
        # the record's keys, beside the screens' and not cut by their limit, but never past the
        # screener's quota at the feed (a claim over it is refused whole, the screens' keys too);
        # what the quota leaves out is said (v0.20.0 server review L2)
        left_out: dict[str, int] = {}
        first: dict[str, list[str]] = {}  # the first few left out, by contract (review L6)
        for name in sorted(outside_names):
            spec = wanted[name]
            index_key = self._index_key(spec["underlying"]) if spec["kind"] == RECORD else None
            members = [(m.key, m.symbol) for m in found.get(name, [])]
            for key, symbol in ([(index_key, None)] if index_key else []) + members:
                if key in seen:
                    continue
                seen.add(key)
                if len(keys) < FEED_QUOTA:
                    keys.append(key)
                else:
                    label = _record_label(spec)
                    left_out[label] = left_out.get(label, 0) + 1
                    if symbol and len(first.setdefault(label, [])) < LEFT_OUT_NAMED:
                        first[label].append(symbol)
        if outside_names:
            self._note_left_out(left_out, first)
        self.keys = frozenset(keys)
        self._listed = {
            m.key: m
            for name in closed & set(found)
            for m in found[name]
            if m.key not in self.keys and m.key not in self._over
        }
        # Known only once a build has succeeded: a reuse rebuild that found the master still
        # downloading built nothing, and the claims a stop kept must stay until it can.
        self._keys_known = self._keys_known or built_ok
        # a key first followed mid-session, or followed again, counts from here (MEDIUM-1)
        followed = self.bars.follow_from(self.keys, now, self.market)
        self.persist(followed.sealed)
        self._keep_gaps(followed)
        self.feed.follow(self.keys)
        self._rebuild_market(now)
        if not built:
            return
        try:
            self.store.write(
                OWNER,
                lambda tx: [
                    tx.universe_replace(
                        name, name.split(":")[0], universe.member_rows(members, listings), now
                    )
                    for name, members in built.items()
                ],
            )
        except StoreError:
            log.exception("the universes could not be written to the store")

    def _anchor(self, name, kind_spec, members, rows, now: int) -> None:
        """Remember where an option window was placed, and say so when it moved."""
        strikes = sorted({rows[m.key].strike for m in members if rows.get(m.key) is not None})
        strikes = [s for s in strikes if s is not None]
        had = self._anchors.pop(name, None)
        if not strikes:
            return
        levels = universe.chain_levels(rows.values(), kind_spec["underlying"], self._today)
        self._anchors[name] = Anchor(tuple(levels), strikes[0], strikes[-1], now)
        if had is not None and (had.low, had.high) != (strikes[0], strikes[-1]):
            self.counts_extra["reanchored"] += 1
            log.info(
                "the %s option window moved from %s-%s to %s-%s",
                kind_spec["underlying"], had.low // 100, had.high // 100,
                strikes[0] // 100, strikes[-1] // 100,
            )  # fmt: skip

    def _month_placed(self, name, kind_spec, members, rows, ltp: int) -> None:
        """Remember where a set of monthly legs was placed: the strike nearest the index then,
        and every strike of that expiry."""
        expiries = {rows[m.key].expiry for m in members if rows.get(m.key) is not None}
        levels = tuple(
            sorted(
                {
                    r.strike
                    for r in rows.values()
                    if r.underlying == kind_spec["underlying"] and r.expiry in expiries and r.strike
                }
            )
        )
        if members and levels:
            self._months[name] = (universe.money_at(levels, ltp), levels)
        else:
            self._months.pop(name, None)

    def _stale_months(self) -> set[str]:
        """The monthly legs to place again: the index has moved three quarters of a strike or
        more from the strike they were placed on, so another strike is the money (the legs held
        include it, one each side of the old one, so the figure is never read off the money
        meanwhile). The quarter past the midpoint keeps a price that hovers between two strikes
        from moving the legs at every tick."""
        out: set[str] = set()
        for name, (centre, levels) in self._months.items():
            frame = self._index_frame(name.partition(":")[2])
            if not (frame and frame.get("ltp")):
                continue
            ltp = int(round(frame["ltp"] * 100))
            at = universe.money_at(levels, ltp)
            if at == centre:
                continue
            step = abs(levels[at] - levels[centre]) / abs(at - centre)
            if abs(ltp - levels[centre]) * 4 >= step * 3:
                out.add(name)
        return out

    def stale_windows(self, now: int) -> set[str]:
        """The built option windows to place again (GA7.1): one placed before the session's first
        minute was over, once that minute is over and the index has a price of the session; and
        one whose index has come within ``universe.EDGE`` strikes of its outermost strike."""
        if now < self._reanchor_after:
            return set()
        opened = self.market.sessions.get("NSE_FO")
        out: set[str] = self._stale_months()
        for name, anchor in self._anchors.items():
            kind_spec = self._window_specs.get(name)
            key = self._index_key(kind_spec["underlying"]) if kind_spec else None
            frame = self._last.get(key) if key is not None else None
            if not (frame and frame.get("ltp")):
                continue
            ltp = int(round(frame["ltp"] * 100))
            if opened is not None:
                settled = opened.start + ANCHOR_AFTER_OPEN_MS
                if anchor.at < settled <= now and self._heard.get(key, 0) >= opened.start:
                    out.add(name)
                    continue
            if universe.near_edge(
                anchor.levels, anchor.low, anchor.high, ltp, self.settings.option_strikes
            ):
                out.add(name)
        return out

    def _index_key(self, underlying: str) -> str | None:
        """The index's own key in the master (``NSE_INDEX|Nifty Bank`` for BANKNIFTY), never a
        guess from the text of a key (MEDIUM-7)."""
        if underlying not in self._index_keys:
            try:
                rows = self.master.rows("NSE_INDEX")
            except universe.MasterUnavailable:
                return None
            self._index_keys = {row.symbol: row.key for row in rows}
        return self._index_keys.get(underlying)

    def _index_frame(self, underlying: str) -> Mapping[str, Any] | None:
        key = self._index_key(underlying)
        return self._last.get(key) if key is not None else None

    def _uni_built(self, universe_spec: Mapping[str, Any]) -> bool:
        """Whether that universe was built today (an empty one too)."""
        return _uni_key(universe_spec) in self._universes

    def window_due(self, now: int | None = None) -> bool:
        """Whether an option window that waited for its index's price can be built now, or a
        built one is to be placed again (``stale_windows``, asked when ``now`` is given)."""
        if any(
            (frame := self._index_frame(spec["underlying"])) is not None and frame.get("ltp")
            for spec in self._waiting.values()
        ):
            return True
        return now is not None and bool(self.stale_windows(now))

    # ---- a watchlist universe, read again at each run (GA7.2) -------------------------------------------
    async def fresh_members(self, universe_spec: Mapping[str, Any], now: int) -> bool:
        """Before a run: the owner's list read again, and its universe built again when what it
        holds changed (or it could not be read when the universes were built). An instrument
        added is followed from now, so its first candle reads "Not checked" as for any
        instrument first followed after the open; one taken out is let go. A list that cannot
        be read now stays as it was last read. Whether the universe changed.

        A NIFTY 100, 200 or 500 has today's closing candles read here, once (M9.2 D4)."""
        if (keys := self._lacks_closes(universe_spec)) and self._over_for_today(now):
            await self.closes.read(keys, self.market.today, self.clock)
            return False
        if universe_spec.get("kind") != "watchlist" or self.lists_reader is None:
            return False
        if self._today is None:
            return False
        list_id, name = int(universe_spec["list_id"]), _uni_key(universe_spec)
        if now - self._list_read_at.get(list_id, -LIST_REREAD_MS) < LIST_REREAD_MS:
            return False
        self._list_read_at[list_id] = now
        try:
            lists = await self.lists_reader([universe_spec])
        except Exception:  # noqa: BLE001  (the reader's own failure; the list stays as read)
            log.warning("the watchlist %s could not be read again before a run", list_id)
            return False
        items = lists.get(list_id)
        if items is None:
            return False
        if name in self._universes and list_mark(items) == self._list_marks.get(list_id):
            return False
        try:
            specs = _active_universes(self.store)
        except StoreError:
            return False
        if name not in {_uni_key(s) for s in specs}:
            return False
        self.refresh_universes(
            specs, now, reuse=True, lists={list_id: items}, rebuild={name},
            outside=self.outside_specs(now),
        )  # fmt: skip
        self.counts_extra["lists_reread"] += 1
        await self.claim()
        return True

    def _over_for_today(self, now: int) -> bool:
        """Whether the shares' day is over: their closing prices are final."""
        grid = self.market.sessions.get("NSE_EQ")
        return grid is not None and now >= epoch_ms(key_day(self.market.today), AFTER_CLOSE_MIN)

    # ---- the key limit, asked before a screen is saved (GA7.3) ----------------------------------------
    async def keys_with(
        self,
        specs: Sequence[Mapping[str, Any]],
        candidate: Mapping[str, Any] | Sequence[Mapping[str, Any]] | None = None,
    ) -> int | None:
        """How many instruments the screener would follow with these universes (the active
        screens' and, when given, one more screen's, with the indices and windows their lines
        read: chains.with_needs): each universe as it is built today, one not built yet read from
        the master off the loop, an option window not placed yet counted at its full size. None
        when that cannot be worked out now (the master being downloaded, a list that cannot be
        read): the save is then not judged on a guess."""
        if self._today is None:
            return None
        if candidate is None:
            more: list[Mapping[str, Any]] = []
        elif isinstance(candidate, Mapping):
            more = [candidate]
        else:
            more = list(candidate)
        wanted: dict[str, Mapping[str, Any]] = {}
        for kind_spec in [*specs, *more]:
            wanted.setdefault(_uni_key(kind_spec), kind_spec)
        keys: set[str] = set()
        counted: dict[str, Sequence[Member]] = {}  # a rollover line's futures are its rows'
        for name, kind_spec in wanted.items():
            kind = kind_spec["kind"]
            unfollowed = _after_the_close(kind_spec)  # its shares take no key (M9.2 D4)
            if kind in ("options", chains.MONTHLY):
                index_key = self._index_key(kind_spec["underlying"])
                keys.add(index_key or f"index:{kind_spec['underlying']}")
            if name in self._universes:
                counted[name] = self._universes[name]
                keys.update(m.key for m in self._universes[name] if not unfollowed)
                continue
            extra: dict[str, Any] = {}
            if kind == "options":  # not placed yet: the whole window, a call and a put a strike
                size = 2 * (2 * self.settings.option_strikes + 1)
                keys.update(f"{name}:{i}" for i in range(size))
                continue
            if kind == chains.MONTHLY:  # not placed yet: the ATM strike and one each side
                keys.update(f"{name}:{i}" for i in range(MONTHLY_KEYS))
                continue
            if kind == "watchlist":
                if self.lists_reader is None:
                    return None
                try:
                    lists = await self.lists_reader([kind_spec])
                except Exception:  # noqa: BLE001
                    return None
                items = lists.get(int(kind_spec["list_id"]))
                if items is None:
                    return None
                extra["items"] = items
            if kind == "index_list":
                extra["names"] = self.lists.kept_names(kind_spec["id"])
            if kind == rollover.ROLL:
                extra["members"] = counted.get(kind_spec["id"], ())
            try:
                if hasattr(self.master, "download") and (
                    (download := self.master.download()) is not None
                    and download[0] == "downloading"
                ):
                    return None
                members, _rows, _missing = await asyncio.to_thread(
                    universe_of, kind_spec, self.master, self._today, extra=extra
                )
            except universe.ListMissing:
                # a list with no file in this release follows nothing (its screen is not checked):
                # 0 keys, so the limit still holds at save for every other screen. It is a
                # FileNotFoundError, so it is caught before the master's (review v0.21.0, server L3)
                continue
            except (universe.MasterUnavailable, FileNotFoundError):
                return None
            counted[name] = members
            keys.update(m.key for m in members if not unfollowed)
        return len(keys)

    async def claim(self) -> None:
        """The keys to follow, claimed at the feed as one whole set (it replaces the last one).
        With no key to follow the claim is dropped, so nothing the screener no longer needs stays
        on the shared socket (HIGH-2); a claim an earlier run left is dropped the same way."""
        try:
            if self.keys:
                await self.feed.put_claims(dict.fromkeys(sorted(self.keys), "full"))
            elif self._held and self._keys_known:
                await self.feed.drop_claims()
            if self.keys or self._keys_known:
                self._held = bool(self.keys)
            self.claim_words = None
        except FeedRefused as exc:
            self.claim_words = str(exc)
            log.error("the feed refused the screener's claims: %s", exc)
        except FeedUnreachable as exc:
            self.claim_words = "the feed is not answering"
            log.warning("the feed did not take the screener's claims: %s", exc)
        self.claimed_at = asyncio.get_running_loop().time()

    # ---- frames ---------------------------------------------------------------------------------------
    def on_frame(self, topic: str, payload: bytes, now: int) -> list[Sealed]:
        self.counts["frames"] += 1
        if topic == HEALTH:
            health = parse_health(payload, now)
            if health is not None:
                self._health = health
                self._watch(now)
                self._rebuild_market(now)
            return []
        try:
            frame = json.loads(payload)
        except ValueError:
            return []
        if not isinstance(frame, dict):
            return []
        frame.setdefault("key", topic)
        self._last[topic] = frame
        self._heard[topic] = now
        tick = self.bars.on_tick(frame, now, self.market)
        if tick.check in ("ok", "auction"):
            self.counts["trades"] += 1
        elif tick.check == "late_trade":
            self.counts["late"] += 1
        return list(tick.sealed)

    def on_clock(self, now: int) -> list[Sealed]:
        self._watch(now)
        windows = self.windows()
        if windows:  # each window's ATM IV at a minute close, for a change over one candle
            chains.mark_minute(self.iv_marks, now, windows, self.index_keys(), self._last)
        return self.bars.on_clock(now, self.market)

    def settle(self, now: int) -> None:
        """Seal and write every minute whose grace is over at ``now``: the run loop calls it
        before it judges, since a run is due the moment its candle's last minute is sealed and
        the feed job seals on a tick of its own."""
        self.persist(self.on_clock(now))

    def _feed_up(self, now: int) -> bool:
        health = self._health
        if health is None or now - health.heard_at > HEALTH_MAX_AGE_MS:
            return False
        up = health.state == "connected" or (self.settings.replay and health.state == "replay")
        if not (up and health.live):
            return False
        return not (health.message_age_s is not None and health.message_age_s > GAP_S)

    def _watch(self, now: int) -> None:
        """Open and close feed pauses as they fall inside today's sessions (S14)."""
        up = self._feed_up(now)
        sessions = list(self.market.sessions.values())
        inside = any(s.start <= now < s.end for s in sessions)
        if not up:
            if self._down_since is None:
                self._down_since = now
            if inside and self._open_pause is None:
                self._open_pause = max(self._down_since, min(s.start for s in sessions))
                log.warning(
                    "the price feed is down; the candles from %s are marked", self._open_pause
                )
                self._open_pause_id = self._keep_pause(self._open_pause)
        else:
            self._down_since = None
            if self._open_pause is not None:
                self._pauses.append(Pause(self._open_pause, now, "feed"))
                if self._open_pause_id is not None:
                    pause_id, self._open_pause_id = self._open_pause_id, None
                    self._end_pause(pause_id, now)
                self._open_pause = None
                log.info("the price feed is back; %d pause(s) today", len(self._pauses))
        self._rebuild_market(now)

    def _keep_pause(self, start: int) -> int | None:
        """A feed pause, recorded as it opens, so a restart today still knows it (MEDIUM-5)."""
        try:
            return self.store.write(
                OWNER, lambda tx: tx.pause_open(self.market.today, start, "feed")
            )
        except StoreError:
            log.exception("a pause of the price feed could not be recorded")
            return None

    def _end_pause(self, pause_id: int, end: int) -> None:
        try:
            self.store.write(OWNER, lambda tx: tx.pause_close(pause_id, end))
        except StoreError:
            log.exception("the end of a pause of the price feed could not be recorded")

    def _keep_gaps(self, followed: Followed) -> None:
        """Each key's gap is kept with its key, so a restart today still marks that key's candles
        (MEDIUM-1). A key let go gets its row at once, open from the moment it was let go, and the
        comeback closes it (at the end of its gap, or at its start when the stretch was no gap), so
        a restart in between keeps the gap from the let-go (round-3 review LOW-A2)."""
        if not (followed.gaps or followed.let_go or followed.back):
            return
        session = self.market.today
        gap_of = dict(followed.gaps)
        rows = self._gap_rows

        def write(tx: Tx) -> dict[str, tuple[int, int]]:
            opened: dict[str, tuple[int, int]] = {}
            for key in followed.back:
                row = rows.get(key)
                gap = gap_of.pop(key, None)
                if row is not None:
                    tx.pause_close(row[0], row[1] if gap is None else gap.end)
                elif gap is not None:
                    tx.pause_open(session, gap.start, gap.cause, end=gap.end, key=key)
            for key, gap in gap_of.items():  # first followed after the open: never let go
                tx.pause_open(session, gap.start, gap.cause, end=gap.end, key=key)
            for key, at in followed.let_go:
                if key not in rows:
                    opened[key] = (tx.pause_open(session, at, UNFOLLOWED, key=key), at)
            return opened

        try:
            opened = self.store.write(OWNER, write)
        except StoreError:
            log.exception("the gaps of instruments let go or followed again could not be recorded")
            return
        for key in followed.back:
            rows.pop(key, None)
        rows.update(opened)

    def _bar_rows(self, sealed: Sequence[Sealed]) -> list[dict[str, Any]]:
        self.counts["sealed"] += len(sealed)
        return [
            {
                "key": s.key, "start": s.bar.start, "o": s.bar.o, "h": s.bar.h, "l": s.bar.low,
                "c": s.bar.c, "v": s.bar.v, "oi": None if s.bar.oi < 0 else s.bar.oi,
                "atp": s.bar.atp or None, "src": "ticks", "flags": s.bar.flags,
                "cum": s.cum, "last_trade": s.bar.until or None,
            }
            for s in sealed
        ]  # fmt: skip

    def persist(self, sealed: Sequence[Sealed]) -> None:
        if not sealed:
            return
        rows = self._bar_rows(sealed)
        try:
            self.store.write(OWNER, lambda tx: tx.bars_put(rows))
        except StoreError:
            log.exception("%d sealed bars could not be written", len(rows))

    async def apersist(self, sealed: Sequence[Sealed]) -> None:
        """``persist``, awaited on the store thread: the feed job's minute's bars no longer hold
        the loop while they are written (0.25 to 0.7 s at a minute close in the readiness run).
        The store thread takes its work in order, so a read or write asked after this one still
        sees these bars; the run loop judges the bars held in memory, never these rows."""
        if not sealed:
            return
        rows = self._bar_rows(sealed)
        try:
            await self.store.awrite(OWNER, lambda tx: tx.bars_put(rows))
        except StoreError:
            log.exception("%d sealed bars could not be written", len(rows))


def _after_the_close(kind_spec: Mapping[str, Any]) -> bool:
    """Whether the universe is a list checked after the close only: its shares are not followed
    tick by tick (the catalog says which; M9.2 D4)."""
    if kind_spec.get("kind") != "index_list":
        return False
    return not cat.INDEX_LISTS.get(kind_spec.get("id"), ("", True))[1]


def _record_label(spec: Mapping[str, Any]) -> str:
    """A record set as the journal and /health name it: "NIFTY strikes and future", "India VIX",
    "F&O futures"."""
    underlying = spec.get("underlying") or ""
    if spec.get("kind") == RECORD:
        return f"{underlying} strikes and future"
    if spec.get("kind") == RECORD_FUTURES:
        return "F&O futures"
    return {"NIFTY": "NIFTY 50", "BANKNIFTY": "NIFTY BANK", chains.VIX: "India VIX"}.get(
        underlying, underlying
    )


def _uni_key(kind_spec: Mapping[str, Any]) -> str:
    kind = kind_spec["kind"]
    extra = kind_spec.get("id") or kind_spec.get("underlying") or kind_spec.get("list_id")
    return f"{kind}:{extra}" if extra is not None else kind


def _active_universes(store) -> list[Mapping[str, Any]]:
    """The active screens' universes, and the indices and option windows their lines read
    (``Plan.uses``, chains.needs), each once."""
    rows = store.read(OWNER, lambda tx: [r for r in tx.screens() if r["status"] == "active"])
    return chains.with_needs((r["spec"]["universe"], plan_of(r["spec"])) for r in rows)


async def _aactive_universes(store) -> list[Mapping[str, Any]]:
    """``_active_universes`` for the feed job: the rows are read on the store thread while the
    loop runs on (review v0.21.0, server L6)."""
    rows = await store.aread(OWNER, lambda tx: [r for r in tx.screens() if r["status"] == "active"])
    return chains.with_needs((r["spec"]["universe"], plan_of(r["spec"])) for r in rows)


def plan_of(stored: Mapping[str, Any]) -> Plan | None:
    """A stored screen's plan; None for one this code cannot compile (it is not run either)."""
    from . import spec

    try:
        return spec.compile_plan(stored)
    except ValueError:
        log.warning(
            "a stored screen could not be compiled; its index and option lines are not followed"
        )
        return None


async def run_feed(service, *, tick_s: float = TICK_S) -> None:
    """The job: the feed link and the live source, registered on the service."""
    if service.store is None:
        return
    client = httpx.AsyncClient(trust_env=False, follow_redirects=False)
    feed = FeedLink(service.settings.feed_zmq, service.settings.feed_url, client)
    master = universe.Master(service.settings.openalgo_db) if service.settings.openalgo_db else None
    if master is None:
        log.error("OpenAlgo's database is not known (DATABASE_URL): no universe can be built")
        feed.close()
        await client.aclose()
        return
    source = LiveSource(
        service.store, feed, master, service.settings, service.clock, service.ensure_calendar()
    )
    source.lists_reader = lambda specs: _watchlists(service, specs)
    source.ex_dates = service.parts.get("exdates")
    source.past = lambda: past_book_of(service)  # M9.1 D4
    source.lists = lists_mod.of(service)
    governor = past_gov.Governor(service.settings.feed_url)
    source.closes = closes.Closes(governor.quotes)
    service.parts["closes"] = source.closes
    service.parts["source"] = source
    service.parts["engine"] = source
    service.parts["record"] = _RecordPart(source)
    receiving: asyncio.Future | None = None
    try:
        last_master_min = -1
        while True:
            now = service.clock()
            moved = _take_moved(service)
            new = source.new_day(now)
            # the day's record, read on the store thread while the loop runs on (L1), and read
            # again when the calendar files moved today's sessions (S2)
            if new or source.follow_calendar(now):
                await source.read_record()
            full = new or _master_due(now, last_master_min, source) or source.master_changed(now)
            # a screen made, edited, resumed, paused or deleted (HIGH-2), or an option window
            # whose index's price has just come (MEDIUM-7): only what is new is built
            # ... or a window to place again at 09:16 or near its edge (GA7.1)
            if full or moved or source.window_due(now) or source.record_moved(now):
                try:  # the record alone runs no screen (SUDARSHAN_SCREENER_RECORD, screener off)
                    specs = (
                        []
                        if service_record_only(service)
                        else await _aactive_universes(service.store)
                    )
                except StoreError:
                    log.exception("the active screens could not be read")
                else:
                    lists = await _watchlists(service, specs)
                    source.refresh_universes(
                        specs, now, reuse=not full, lists=lists, outside=source.outside_specs(now)
                    )
                if full:
                    last_master_min = _minute(now)
                await source.claim()
            loop = asyncio.get_running_loop()
            if source.keys and loop.time() - source.claimed_at > CLAIM_RENEW_S:
                await source.claim()
            # one receive, kept across ticks until it answers: a receive cancelled at the tick
            # (``wait_for``) could have taken a frame in the same turn of the loop, and that
            # frame was lost (a health frame among them: two lost in a row read as a feed gap)
            if receiving is None:
                receiving = asyncio.ensure_future(feed.receive())
            done, _ = await asyncio.wait({receiving}, timeout=tick_s)
            frames = []
            if done:
                receiving, taken = None, receiving
                frames = taken.result()
            now = service.clock()
            sealed: list[Sealed] = []
            for topic, payload in frames:
                sealed.extend(source.on_frame(topic, payload, now))
            await source.record_tick(now)  # its writes awaited on the store thread (L1)
            sealed.extend(source.on_clock(now))
            await source.apersist(sealed)  # so are the minute's bars (readiness run, left open 3)
            await source.amark_seen(now)
    finally:
        if receiving is not None:
            await cancel_and_wait(receiving)
        feed.close()
        await client.aclose()
        await governor.aclose()


async def _watchlists(service, specs: Sequence[Mapping[str, Any]]) -> dict[int, list]:
    """The items of the owner's lists that watchlist universes name, read through the bridge's
    internal route (the service's sealed link); a list that cannot be read is left out, so its
    universe is not loaded rather than empty."""
    link = service.parts.get("link")
    wanted = {int(s["list_id"]) for s in specs if s.get("kind") == "watchlist"}
    out: dict[int, list] = {}
    if link is None or not wanted:
        return out
    for list_id in sorted(wanted):
        try:
            found = await link.watchlist_read(list_id)
        except Exception as exc:  # noqa: BLE001  (the link's own failure words)
            log.warning("the watchlist %s a screen looks at could not be read: %s", list_id, exc)
            continue
        if found is not None:
            out[list_id] = list(found.get("items") or ())
    return out


class _RecordPart:
    """/health's ``record`` part."""

    def __init__(self, source: LiveSource):
        self.source = source

    def status(self) -> dict[str, Any]:
        return self.source.record_status()


def service_record_only(service) -> bool:
    """The screener is off and only the day's record runs (SUDARSHAN_SCREENER_RECORD)."""
    return bool(getattr(service, "record_only", False))


def session_of(at: int) -> int:
    moment = datetime.fromtimestamp(at / 1000, IST)
    return moment.year * 10000 + moment.month * 100 + moment.day


def _series(rows: Sequence[Mapping[str, Any]], column: str) -> tuple[float, ...]:
    """A record column's values, the 252 newest sessions oldest first (rows come newest first)."""
    values = [float(r[column]) for r in rows if r.get(column) is not None][:252]
    return tuple(reversed(values))


def _take_moved(service) -> bool:
    """Whether an op changed the active screens or what they look at since the last tick."""
    take = getattr(service, "take_screens_moved", None)
    return bool(take()) if callable(take) else False


async def release_claims(service, *, waits: Sequence[float] = (0.0, 5.0, 30.0, 120.0, 600.0)):
    """The screener is off (switched off, or kept off): the feed may still keep the keys an
    earlier run claimed, so they are dropped, asked again with growing waits until the feed
    answers, as market alerts do (HIGH-2). A plain stop keeps them for the restart."""
    url = f"{service.settings.feed_url.rstrip('/')}/claims/{CLIENT}"
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        for wait in waits:
            await asyncio.sleep(wait)
            try:
                answer = await client.delete(url, timeout=5.0, headers=auth_headers(CLIENT))
            except httpx.HTTPError:
                continue
            if answer.status_code == 200:
                log.info("the screener is off; the price feed no longer keeps its instruments")
                return
    log.warning("the screener is off, but the price feed did not answer to drop its instruments")


def _hms(at: int) -> str:
    return datetime.fromtimestamp(at / 1000, IST).strftime("%H:%M:%S")


def _minute(now: int) -> int:
    moment = datetime.fromtimestamp(now / 1000, IST)
    return moment.hour * 60 + moment.minute


def _master_due(now: int, last_min: int, source: LiveSource) -> bool:
    """Rebuild the universes once after 09:00 (the daily download), or every 5 minutes while
    the master is not ready."""
    minute = _minute(now)
    if not source.master_ready:
        return last_min < 0 or minute - last_min >= 5
    return last_min < MASTER_AT_MIN <= minute


__all__ = ["CLIENT", "FeedLink", "LiveSource", "release_claims", "run_feed", "universe_of"]
