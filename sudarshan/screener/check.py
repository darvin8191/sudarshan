"""The replay check (M9.1, design 7.2): what the screener would have found on a recorded day, offline.

    python -m sudarshan.screener.check /var/lib/sudarshan-feed/ticks/2026-10-28.jsonl.gz --from-db
    python -m sudarshan.screener.check /var/lib/sudarshan-feed/ticks/2026-10-28.jsonl.gz --from-db --compare

Runs the pure pipeline (bars, runs, membership, the alert policy) over the feed's recording of a
day with the tick clock (each tick's own ``ts_recv``; the 1 s timer runs on it) and the
calendar, and prints each run: its time, the screen, matches, entered, exited, not checked and
whether a digest would have been told. It sends nothing and writes nothing: screener.db is opened
read-only (never created or migrated) for the active screens and their universes; a ``--spec``
file (one screen as JSON) and ``--keys`` run it without a database, for CI's synthetic
recordings.

``--compare`` checks each run against the live ``run`` rows of the same day: a difference on a
run the service marked repaired or late is listed as explained; any other difference, or a run
the service made that the replay did not (or the other way round), exits 1. A clean check prints
"Replay check: N runs compared, all match" and exits 0. With ``--from-db`` each screen starts the
day with the members it carried from earlier days (a member touched today is taken as matching
at the start), so they are not counted as the day's entries.

Before the screener was ever switched on there is no screener.db: use ``--spec`` and ``--keys``.

What a recording cannot hold is left out, as the service would in replay (``replay=True``): the
exchange's status and the feed's health are not recorded, so the feed counts as healthy within
the session and no pause is marked; the auction print is judged as recorded. Nor are the
portfolio's ex-dates (M9.13): days to an ex-date are "Not checked" in a replay, and a difference
on a run of a screen that counts them is listed as explained. So is one of a screen on NIFTY 100,
200 or 500 (M9.2 D4), whose closing prices the service read from Upstox after the close. Days to an expiry come from the
contract's own symbol and the calendar, as in the service, and are judged.

With ``--from-db`` the days before the recorded one are read from the same file while past days
are switched on (M9.1 D4, history/replay.py), so a day or week condition is judged as the service
judged it.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from sudarshan.alerts.market.clock import Feed, Market
from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import (
    day_key,
    epoch_ms,
    previous_trading_day,
    segment_of,
    sessions_of,
)
from sudarshan.autologin.schedule import (
    EXTRA_TRADING_DAYS_FILE,
    HOLIDAYS_FILE,
    IST,
    TradingCalendar,
)

from . import alerting as al
from . import (
    breadth,
    candles,
    chains,
    events,
    moments,
    options,
    rollover,
    scheduler,
    spec,
    universe,
    unusual,
    words,
)
from . import membership as mem
from . import ops as _ops  # noqa: F401  (first: screen_ops and dashboard_ops import each other)
from .bars import Bars
from .engine import Context, Subject, timeframes
from .history import live as past_live  # M9.1 D4: the days before the replayed one
from .history.replay import book_from
from .runs import Judged, Member, evaluate
from .screen_ops import sched_screen
from .store import OWNER, open_read_only
from .types import (
    DAY,
    HIT,
    MINUTE_TFS,
    NO_OPTIONS,
    NOT_CHECKED,
    WEEK,
    Plan,
    RunKey,
    Series,
    Why,
)
from .universe import Listing

CLEAN, DIFFERENT, CANNOT = 0, 1, 2


def read_recording(path: Path) -> Iterator[tuple[str, int, dict]]:
    """(key, ts_recv, frame) per recorded tick, as sudarshan.feed.replay reads them."""
    from sudarshan.feed.replay import read_ticks

    for key, ts_recv, payload in read_ticks(path):
        try:
            frame = json.loads(payload)
        except ValueError:
            continue
        if isinstance(frame, dict) and ts_recv:
            frame.setdefault("key", key)
            yield key, ts_recv, frame


@dataclass
class ReplaySource:
    """runs.Source over the bars built from the recording."""

    bars: Bars
    market: Market
    members_by_universe: Mapping[str, Sequence[Member]]
    last: dict[str, Mapping[str, Any]] = field(default_factory=dict)
    #: The exchange's sessions from the recorded day on, as the service counts them (M9.13).
    trading_days: tuple[int, ...] = ()
    #: The universes' listings from screener.db (strike, call or put): an option window's chain.
    listings: Mapping[str, Listing] = field(default_factory=dict)
    iv_marks: chains.IvMarks = field(default_factory=chains.IvMarks)
    #: What a run reads from the day's closing record, as screener.db keeps it (``--from-db``):
    #: yesterday's open interest by key, the stored days of each underlying's monthly ATM IV and
    #: of India VIX before the replayed day (oldest first), and the session before's nearest IV.
    prev_oi: Mapping[str, int] = field(default_factory=dict)
    #: Each underlying's nearest future's closing open interest on the days before.
    oi_history: Mapping[str, Sequence[int]] = field(default_factory=dict)
    iv_history: Mapping[str, Sequence[float]] = field(default_factory=dict)
    vix_history: Sequence[float] = ()
    iv_before: Mapping[str, float] = field(default_factory=dict)
    #: The F&O breadth last worked out, with the moment it was asked for.
    counted: tuple[int, breadth.Breadth] | None = None
    #: Each option window's unusual activity last worked out, with the moment it was asked for.
    busy: tuple[int, dict[str, Mapping[str, Any]]] | None = None
    #: Each underlying's two futures a rollover line reads; None until one asks.
    months_of: rollover.Months | None = None
    #: The days before the replayed one (``--from-db``); None: past days were switched off.
    past: Any = None

    def members(self, universe: Mapping[str, Any]) -> Sequence[Member]:
        return self.members_by_universe.get(_uni_key(universe), [])

    def windows(self, of: str = "options") -> dict[str, list[Listing]]:
        """Each option window the service followed for the screens, as screener.db keeps it
        (``of`` ``chains.MONTHLY``: the monthly legs an IV rank line reads)."""
        out: dict[str, list[Listing]] = {}
        for name, members in self.members_by_universe.items():
            kind, _, under = name.partition(":")
            if kind == of and under:
                out[under] = [self.listings[m.key] for m in members if m.key in self.listings]
        return out

    def index_keys(self) -> dict[str, str]:
        return {
            m.symbol: m.key
            for name, members in self.members_by_universe.items()
            if name.startswith(chains.BENCH + ":")
            for m in members
        }

    def mark_iv(self, now: int) -> None:
        windows = self.windows()
        if windows:
            chains.mark_minute(self.iv_marks, now, windows, self.index_keys(), self.last)

    def _join(self, key: str, boundary: int, cp: int | None):
        """M9.1 D4: the day and week candles with the days before in front, or why not."""
        day = candles.read(self.bars, key, DAY, self.market, boundary)
        return past_live.join(
            self.past, key, day, self.market, self.trading_days, boundary, cp, None
        )

    def _join_15(self, key: str, own, boundary: int, cp: int | None, needs):
        """M9.1 D4: today's candles of 15 minutes and more with those of earlier days in front."""
        day = candles.read(self.bars, key, DAY, self.market, boundary)
        grid = self.market.sessions.get(segment_of(key))
        return past_live.join_15(
            self.past, key, own, day, self.market, self.trading_days, boundary, cp, None,
            needs=needs, holds=lambda tf: candles.day_holds(tf, grid),
            pauses=self.market.pauses + self.bars.gaps(key),
        )  # fmt: skip

    def subject(self, member: Member, plan: Plan, boundary: int) -> Subject | Why | None:
        frame = self.last.get(member.key)
        if frame is None and not self.bars.bars(member.key):
            return None
        series: dict[Any, Series] = {}
        for tf in timeframes(plan):  # the run's own timeframe too, as the live source
            if tf in MINUTE_TFS or tf == DAY:
                series[tf] = candles.read(self.bars, member.key, tf, self.market, boundary)
            else:
                series[tf] = Series.of(tf, [])
        own = self.market.sessions.get(member.segment)
        row = None
        if "greeks" in plan.uses:  # an option strike's own Greeks, as the live source reads them
            closed = chains.closes_of(self.market.sessions)["fo_close"]
            at = self.market.feed.heard_at or boundary
            row = chains.row_greeks(member.symbol, frame, at, closed)
        if "rollover" in plan.uses:
            row = {**(row or {}), "rollover": self._rollover(member, boundary)}
        if "unusual" in plan.uses:
            row = {**(row or {}), "unusual": self._unusual(member, boundary)}
        if "oi_pctile" in plan.uses:
            row = {**(row or {}), "oi_pctile": self._oi_rank(member, frame, boundary)}
        cp, year = paise(frame.get("cp")) if frame else None, None
        sizes = past_live.sizes_15(plan) if self.past is not None else ()
        if sizes:  # M9.1 D4: the 15-minute candles of earlier days
            found = self._join_15(
                member.key, {tf: series[tf] for tf in sizes}, boundary, cp, plan.need
            )
            if isinstance(found, Why):
                return found
            series |= found
        if self.past is not None and past_live.reads_past(plan):  # M9.1 D4
            joined = self._join(member.key, boundary, cp)
            if isinstance(joined, Why):
                return joined
            series |= {DAY: joined.days, WEEK: joined.weeks}
            year = None if isinstance(joined.year, Why) else joined.year
        return Subject(
            member.symbol,
            series,
            cp=cp,
            year=year,
            auction_end=own.end if (member.cas and own is not None) else None,
            printed=self.bars.printed(member.key, self.market.today) if member.cas else False,
            expiry=events.contract_expiry(member.symbol, member.segment),
            underlying=chains.underlying_of(member.symbol, member.segment),
            prev_oi=self.prev_oi.get(member.key),
            row=row,
            moments=lambda window: self._moments(member.key, window, boundary),
        )

    def _moments(self, key: str, window: tuple, boundary: int):
        return moments.pair(self.bars, key, window, boundary, self.market)

    def _oi_rank(self, member: Member, frame: Mapping[str, Any] | None, boundary: int):
        """As the live source's, on the days screener.db holds before the replayed one."""
        now = moments.oi_at(
            self.bars, member.key, boundary, self.market, frame, self.prev_oi.get(member.key)
        )
        if isinstance(now, Why):
            return now
        under = chains.underlying_of(member.symbol, member.segment)
        return options.percentile(self.oi_history.get(under, ()), now)

    def _unusual(self, member: Member, boundary: int):
        """As the live source's, on the window screener.db says was followed."""
        under = chains.underlying_of(member.symbol, member.segment)
        if self.busy is None or self.busy[0] != boundary:
            self.busy = (boundary, {})
        found = self.busy[1]
        if under not in found:
            rows = self.windows().get(under, ())
            found[under] = unusual.of_window(rows, boundary, self.bars, self.market)
        return found[under].get(member.key, Why(NO_OPTIONS, (under,)))

    def _rollover(self, member: Member, boundary: int):
        """As the live source's, on the futures screener.db says were followed for the line."""
        if self.months_of is None:
            self.months_of = rollover.followed(self.members_by_universe, chains.underlying_of)
        return rollover.answer(
            self.months_of.get(chains.underlying_of(member.symbol, member.segment), ()),
            boundary, bars=self.bars, market=self.market, frames=self.last,
            prev_oi=self.prev_oi,
            days=self.trading_days if self.trading_days[:1] == (self.market.today,) else (),
        )  # fmt: skip

    def context(self, boundary: int, session: int) -> Context:
        """As the live source's: the index's candles from the recording's bars, the chains from
        each key's last recorded frame at the tick clock, and the stored days of the day's
        closing record when screener.db was read (``--from-db``)."""
        days = self.trading_days if self.trading_days[:1] == (session,) else ()
        index_keys, windows = self.index_keys(), self.windows()
        monthlies = self.windows(chains.MONTHLY)
        view = None
        if windows or monthlies or chains.VIX in index_keys:
            at = self.market.feed.heard_at or boundary
            view = chains.view(
                windows, index_keys, self.last, at=at, boundary=boundary, marks=self.iv_marks,
                monthlies=monthlies, iv_history=self.iv_history, iv_before=self.iv_before,
                vix_history=self.vix_history, **chains.closes_of(self.market.sessions),
                moments=lambda key, window: self._moments(key, window, boundary),
            )  # fmt: skip

        def read(key: str, tf) -> Series | None:
            if self.past is not None and tf in (DAY, WEEK):  # M9.1 D4
                joined = self._join(key, boundary, None)
                if isinstance(joined, Why):
                    return None
                return joined.days if tf == DAY else joined.weeks
            if tf in MINUTE_TFS or tf == DAY:
                own = candles.read(self.bars, key, tf, self.market, boundary)
                if self.past is None or tf not in past_live.TFS:
                    return own
                found = self._join_15(key, {tf: own}, boundary, None, {})
                return own if isinstance(found, Why) else found[tf]
            return None

        return Context(
            boundary, session, self.market.previous, opens=self._opens,
            bench=chains.bench(index_keys, read), options=view, trading_days=days,
            breadth=lambda what: self.breadth(boundary).share(what),
        )  # fmt: skip

    def breadth(self, at: int) -> breadth.Breadth:
        """The F&O breadth as the live source reads it, on the universes screener.db kept."""
        if self.counted is None or self.counted[0] != at:
            found = breadth.read(
                self.bars, self.market, self.last, at,
                stocks=self.members_by_universe.get("fno_stocks"),
                futures=self.members_by_universe.get("fno_futures"), prev_oi=self.prev_oi,
            )  # fmt: skip
            self.counted = (at, found)
        return self.counted[1]

    def _opens(self, session: int) -> int | None:
        """When the cash session of ``session`` opened, as the live source answers it: what an
        opening range is counted from. Without it every opening-range line (ORB breakout, the
        follow-through presets) read "no opening range" in the replay and never matched."""
        found = self.market.sessions.get("NSE_EQ")
        return found.start if found is not None and found.key == session else None

    def prices(self, member: Member) -> tuple[int | None, int | None]:
        frame = self.last.get(member.key)
        return (paise(frame.get("ltp")), paise(frame.get("cp"))) if frame else (None, None)

    def printed(self, member: Member) -> bool:
        return self.bars.printed(member.key, self.market.today)

    def printed_at(self, member: Member) -> int | None:
        return self.bars.printed_at(member.key, self.market.today)


@dataclass
class RunLine:
    """One run the replay made."""

    run_key: str
    screen: str
    at: int
    matched: int
    entered: tuple[str, ...]
    exited: tuple[str, ...]
    not_checked: int
    told: bool
    why: str
    late: bool


def _uni_key(kind_spec: Mapping[str, Any]) -> str:
    kind = kind_spec["kind"]
    extra = kind_spec.get("id") or kind_spec.get("underlying") or kind_spec.get("list_id")
    return f"{kind}:{extra}" if extra is not None else kind


def market_for(day: date, calendar: TradingCalendar, auction: frozenset[str], now: int) -> Market:
    sessions = sessions_of(
        day, trading_day=calendar.is_trading_day(day), window=events.day_window(calendar, day)
    )
    previous = previous_trading_day(day, calendar.is_trading_day)
    return Market(
        day_key(day), sessions, day_key(previous) if previous else 0, {},
        Feed("replay", True, now), (), True, auction,
    )  # fmt: skip


def members_from_keys(keys: Iterable[str]) -> list[Member]:
    """A universe for a synthetic recording: every key as it is, the symbol its tail."""
    out = []
    for key in sorted(set(keys)):
        segment, _, tail = key.partition("|")
        exchange = {"NSE_EQ": "NSE", "NSE_FO": "NFO", "NSE_INDEX": "NSE_INDEX"}.get(
            segment, segment
        )
        out.append(Member(key, tail or key, exchange, segment, False))
    return out


async def replay_day(
    ticks: Iterable[tuple[str, int, dict]],
    screens: Sequence[Mapping[str, Any]],
    universes: Mapping[str, Sequence[Member]],
    calendar: TradingCalendar,
    *,
    day: date | None = None,
    members: Mapping[int, Mapping[str, mem.Row]] | None = None,
    listings: Mapping[str, Listing] | None = None,
    stored: Mapping[str, Any] | None = None,
) -> list[RunLine]:
    """The pipeline over one day's ticks, judged at each tick's arrival. ``members`` are the
    screens' members at the day's start (``--from-db``): carried from earlier days, they are not
    entries of this day. ``universes`` may hold the indices and option windows the screens' lines
    read (``bench:NIFTY``, ``options:NIFTY``, chains.needs) with their ``listings``. ``stored`` is
    what the runs read from the day's closing record (``_record_from_db``).

    The clock walks on after the last tick to the day's last check (the after-close checks at
    16:05, a last candle held for the closing auction or an index's closing value): a recording
    ends when the exchange stops sending, and the service made those runs all the same."""
    bars = Bars()
    ticks = iter(ticks)
    first = next(ticks, None)
    if first is None:
        return []
    day = day or datetime.fromtimestamp(first[1] / 1000, IST).date()
    auction = frozenset(m.key for members in universes.values() for m in members if m.cas)
    market = market_for(day, calendar, auction, first[1])
    source = ReplaySource(
        bars, market, universes, trading_days=events.ahead(day, calendar.is_trading_day),
        listings=dict(listings or {}), **dict(stored or {}),
    )  # fmt: skip
    # a screen made or changed after the replayed day did not run on it as it is now
    day_end = epoch_ms(day + timedelta(days=1), 0)
    screens = [row for row in screens if sched_screen(row).since < day_end]
    plans = {row["id"]: spec.compile_plan(row["spec"]) for row in screens}
    sched = [_on_the_day(sched_screen(row), day) for row in screens]
    rows: dict[int, dict[str, mem.Row]] = {
        row["id"]: dict((members or {}).get(row["id"], {})) for row in screens
    }
    told: dict[int, dict[str, al.Told]] = {row["id"]: {} for row in screens}
    paused: dict[int, bool] = {row["id"]: False for row in screens}
    recorded: set[str] = set()
    lines: list[RunLine] = []
    clock = first[1] - first[1] % 1000

    async def run_due(now: int, closed_by: int | None = None) -> None:
        market_now = Market(*market[:4], Feed("replay", True, now), (), True, auction)
        source.market = market_now
        for due in scheduler.due(sched, market_now.sessions, now, recorded.__contains__,
                                 waits=lambda s: _waits(source, screens, s)):  # fmt: skip
            if closed_by is not None and due.boundary.end > closed_by:
                continue  # its candle had not closed when the recording ended: not this day's
            recorded.add(str(due.key))
            row = next(r for r in screens if r["id"] == due.screen.id)
            plan = plans[row["id"]]
            members = list(source.members(row["spec"]["universe"]))
            judged = await evaluate(
                plan, members, source, source.context(due.boundary.end, due.key.session)
            )
            lines.append(_apply(row, due, judged, rows[row["id"]], told[row["id"]], paused, now))

    for key, ts_recv, frame in [first, *ticks]:
        while clock <= ts_recv:  # the service's 1 s timer, on the recording's clock
            source.market = Market(*market[:4], Feed("replay", True, clock), (), True, auction)
            bars.on_clock(clock, source.market)
            source.mark_iv(clock)
            await run_due(clock)
            clock += 1000
        source.market = Market(*market[:4], Feed("replay", True, ts_recv), (), True, auction)
        source.last[key] = frame
        bars.on_tick(frame, ts_recv, source.market)
    # the last checks may come long after the last tick: walk the clock on to them, and the
    # grace after (at least the six seconds in which the last candle seals and runs). Only the
    # candles that had closed when the recording ended (a minute's slack for a quiet last
    # minute): a recording cut during the day is replayed up to there and no further.
    closed_by = clock + _QUIET_END_MS
    end = max([clock + 6000, *(_last_check(s, market.sessions) for s in sched)])
    while clock <= end:
        source.market = Market(*market[:4], Feed("replay", True, clock), (), True, auction)
        bars.on_clock(clock, source.market)
        await run_due(clock, closed_by)
        clock += 1000
    return lines


#: After a screen's last boundary: the grace, and the longest hold of a last cash candle.
_AFTER_LAST_MS = 20_000
#: How long before a candle's close a recording may fall silent and still hold that candle.
_QUIET_END_MS = 60_000


def _last_check(screen: scheduler.Screen, sessions: Mapping[str, Any]) -> int:
    """The latest moment a screen's last run of the day can be made: its last boundary, or the
    end of the day's last session when that is later (a last candle held for the closing auction
    or an index's closing value runs at that end), and a little after."""
    found = scheduler.boundaries(screen, sessions)
    if not found:
        return 0
    ends = [s.end for s in sessions.values()]
    return max(found[-1].at, *ends) + _AFTER_LAST_MS


def _on_the_day(screen: scheduler.Screen, day: date) -> scheduler.Screen:
    """A version that began on the replayed day starts there, as the service ran it; one that
    began on another day is replayed over the whole day."""
    start, end = epoch_ms(day, 0), epoch_ms(day + timedelta(days=1), 0)
    return screen if start <= screen.since < end else replace(screen, since=0)


def _waits(source, screens, screen_sched) -> scheduler.Waits:
    """What the screen's members make its last cash candle wait for, as the service asks."""
    row = next(r for r in screens if r["id"] == screen_sched.id)
    return scheduler.waits_of(source.members(row["spec"]["universe"]), source.printed_at)


def _apply(
    row, due, judged: Sequence[Judged], rows: dict[str, mem.Row], told: dict, paused: dict, now: int
) -> RunLine:
    stored = row["spec"]
    target = stored.get("target") or {}
    grace = mem.Grace.of(target.get("grace"))
    results = [
        mem.Result(
            j.member.key,
            j.member.symbol,
            j.member.exchange,
            j.outcome.kind,
            j.outcome.rank,
            j.prices[0],
        )
        for j in judged
    ]
    applied = mem.apply_run(
        rows, results, mem.Run(len(rows) + 1, due.boundary.end, due.key.session, due.key.version, last=due.last),
        grace, items={}, max_adds=target.get("max_adds_per_run", 10),
        order=(stored.get("rank") or {}).get("order", "desc"), free=mem.LIST_MAX,
    )  # fmt: skip
    rows.update(applied.rows)
    entered, exited = al.named(applied.changes)
    matched = sum(1 for j in judged if j.outcome.kind == HIT)
    policy = al.Policy.of(stored.get("alerts"))
    decision = al.decide(
        policy, al.Facts(due.key.session, due.key.k, matched, entered, exited, now if due.late else None),
        told, paused=paused[row["id"]],
    )  # fmt: skip
    if decision.tell:
        told.update(decision.told)
        if decision.pause:
            paused[row["id"]] = True
    return RunLine(
        str(due.key), row["name"], due.boundary.end, matched,
        tuple(n.symbol for n in entered), tuple(n.symbol for n in exited),
        sum(1 for j in judged if j.outcome.kind == NOT_CHECKED),
        decision.tell, words.told_words(decision, policy), due.late,
    )  # fmt: skip


def line_words(line: RunLine) -> str:
    parts = [
        words.hm(line.at), line.screen, f"{line.matched} matched",
        f"{len(line.entered)} entered" + (f" ({', '.join(line.entered[:5])})" if line.entered else ""),
        f"{len(line.exited)} left" + (f" ({', '.join(line.exited[:5])})" if line.exited else ""),
    ]  # fmt: skip
    if line.not_checked:
        parts.append(f"{line.not_checked} not checked")
    parts.append(("digest: " if line.told else "") + line.why)
    if line.late:
        parts.append("late")
    return "  ".join(parts)


#: Why a run of a screen that counts days to an ex-date may differ from the service's (M9.13).
EX_DATES = (
    "the screen counts days to an ex-date, from the portfolio, which a recording does not hold"
)
#: Why a run of a screen on NIFTY 100, 200 or 500 may (M9.2 D4).
LISTED = (
    "its shares are not followed tick by tick, so a recording does not hold them: the service read "
    "their closing prices from Upstox after the close"
)


def _paused_before(pauses: Sequence[tuple[int, int | None]], at: int) -> int | None:
    """When the latest pause that began before ``at`` (a run's candle end) began; None: none."""
    began = [start for start, _end in pauses if start < at]
    return max(began) if began else None


def _gap_before(gaps: Sequence[tuple[int, int | None]], at: int) -> tuple[int, int | None] | None:
    """The latest of a screen's instruments' own pauses that began before ``at`` (a run's candle
    end), as (start, end); None: none."""
    began = [gap for gap in gaps if gap[0] < at]
    return max(began, key=lambda gap: gap[0]) if began else None


#: Why a run's entries and exits may differ for a screen with members from earlier days.
CARRIED = (
    "the screen had members from an earlier day, or ones you pinned or removed: how each stood "
    "this morning and what you did during the day are not in a recording; the matches agree"
)


def compare(
    lines: Sequence[RunLine],
    live: Sequence[Mapping[str, Any]],
    ex_dates: frozenset[int] = frozenset(),
    carried: frozenset[int] = frozenset(),
    pauses: Sequence[tuple[int, int | None]] = (),
    gaps: Mapping[int, Sequence[tuple[int, int | None]]] | None = None,
    listed: frozenset[int] = frozenset(),
) -> tuple[list[str], list[str]]:
    """(explained, unexplained) differences between the replay and the live run rows; ``listed``
    are the screens whose shares no tick was recorded of (``universe.after_the_close``), ``ex_dates``
    are the screens whose lines count days to an ex-date, ``carried`` those with members from
    earlier days: for these a difference in who entered or left, with the same number matched,
    is explained (the replay starts each such member as matching, with no miss counted; the
    service knew how it stood). A different number matched is never explained by it.
    ``pauses`` are the day's stretches the service did not see (its feed down, the service
    stopped: (start, end) in epoch ms): a run after one began is explained when the service left
    instruments Not checked in it, or when the same number matched and only who entered or left
    differs (a Not checked is never a miss, so the members' misses differ from then on); the
    replay sees the recording whole. ``gaps`` are, by screen, the stretches the service did not
    follow that screen's own instruments (their own pauses): first followed after the open (the
    screener switched on, the screen made or resumed later, a restart for an instrument the store
    held no bar of) or followed again after a break. A run of that screen after one began is
    explained by the same rule (switch-on rehearsal S1, v0.24.0: a late switch-on failed its
    first evening check on the very checks the service had rightly left Not checked)."""
    gaps = gaps or {}
    explained, unexplained = [], []
    by_key = {row["run_key"]: row for row in live if row["status"] == "done"}
    seen = set()
    for line in lines:
        row = by_key.get(line.run_key)
        seen.add(line.run_key)
        if row is None:
            unexplained.append(
                f"{line.run_key}: the service made no run; the replay found {line.matched} matched"
            )
            continue
        same = (row["matched"], row["entered"], row["exited"]) == (
            line.matched,
            len(line.entered),
            len(line.exited),
        )
        if same:
            continue
        text = (
            f"{line.run_key}: service {row['matched']} matched, {row['entered']} entered, {row['exited']} left; "
            f"replay {line.matched} matched, {len(line.entered)} entered, {len(line.exited)} left"
        )
        marks = row.get("marks") or {}
        screen = RunKey.parse(line.run_key).screen
        unseen = row.get("not_checked") or row["matched"] == line.matched
        in_run = f", {row['not_checked']} in this run)" if row.get("not_checked") else ")"
        if screen in ex_dates:
            explained.append(f"{text} ({EX_DATES})")
        elif screen in listed:
            explained.append(f"{text} ({LISTED})")
        elif screen in carried and row["matched"] == line.matched:
            explained.append(f"{text} ({CARRIED})")
        elif (began := _paused_before(pauses, line.at)) is not None and unseen:
            # the service left what it had not seen Not checked (never a miss), so from the pause
            # on its members' misses, and with them who enters and leaves, differ from a replay
            # that saw the recording whole
            explained.append(
                f"{text} (the service's feed or the service itself paused at {words.hm(began)} "
                f"that day: it left what it had not seen not checked" + in_run
            )
        elif (gap := _gap_before(gaps.get(screen, ()), line.at)) is not None and unseen:
            # the same for the screen's own instruments: not watched from the open (a late
            # switch-on), or let go and followed again, and their candles Not checked till then
            explained.append(
                f"{text} (the service did not follow this screen's instruments from "
                f"{words.hm(gap[0])}" + (f" to {words.hm(gap[1])}" if gap[1] is not None else "")
                + " that day, as after a switch-on or a screen made after the open: it left "
                "what it had not seen not checked" + in_run
            )  # fmt: skip
        elif marks.get("repaired") or marks.get("late") is not None:
            explained.append(
                text
                + " (the service's run was "
                + ("repaired" if marks.get("repaired") else "late")
                + ")"
            )
        else:
            unexplained.append(text)
    for key in by_key:
        if key not in seen:
            unexplained.append(f"{key}: the service made this run; the replay did not")
    return explained, unexplained


def _say(text: str) -> None:
    sys.stdout.write(text + "\n")


def main(argv: Sequence[str] | None = None, say: Callable[[str], None] = _say) -> int:
    parser = argparse.ArgumentParser(description="the screener's replay check")
    parser.add_argument("recording", type=Path)
    parser.add_argument(
        "--from-db", action="store_true", help="the active screens and universes of screener.db"
    )
    parser.add_argument(
        "--db", type=Path, default=None, help="screener.db (default: the state directory's)"
    )
    parser.add_argument(
        "--spec", type=Path, default=None, help="one screen as JSON (no database needed)"
    )
    parser.add_argument(
        "--keys", default=None, help="comma-separated keys as the universe (with --spec)"
    )
    parser.add_argument("--screen", type=int, default=None, help="only this screen id")
    parser.add_argument("--compare", action="store_true", help="compare with the live run rows")
    parser.add_argument("--holidays", type=Path, default=Path(HOLIDAYS_FILE))
    parser.add_argument("--extra-days", type=Path, default=Path(EXTRA_TRADING_DAYS_FILE))
    args = parser.parse_args(argv)
    if not args.recording.is_file():
        say(f"No recording at {args.recording}.")
        return CANNOT
    calendar = TradingCalendar(args.holidays, args.extra_days)
    screens: list[dict] = []
    universes: dict[str, Sequence[Member]] = {}
    engine = None
    if args.from_db or args.compare:
        from . import store as store_module

        path = args.db or store_module.default_path()
        try:
            engine = open_read_only(path)
        except Exception as exc:  # StoreError in words
            say(f"screener.db could not be opened read-only: {exc}")
            return CANNOT
    try:
        if args.spec is not None:
            try:
                stored = spec.check(json.loads(args.spec.read_text(encoding="utf-8")))
            except Exception as exc:
                say(f"The screen file could not be used: {exc}")
                return CANNOT
            screens = [
                {
                    "id": args.screen or 0,
                    "version": 1,
                    "name": stored["name"],
                    "spec": stored,
                    "status": "active",
                }
            ]
        elif engine is not None:
            screens = _screens_from_db(engine, args.screen)
        if not screens:
            say("No active screen to replay.")
            return CANNOT
        listings: dict[str, Listing] = {}
        if args.keys:
            members = members_from_keys(k.strip() for k in args.keys.split(",") if k.strip())
            universes = {_uni_key(row["spec"]["universe"]): members for row in screens}
        elif engine is not None:
            universes = _universes_from_db(engine, screens)
        if engine is not None:  # the indices and option windows the lines read, as followed
            wanted = chains.with_needs(
                (row["spec"]["universe"], spec.compile_plan(row["spec"])) for row in screens
            )
            names = [chains.uni_key(s) for s in wanted if s["kind"] in chains.LINE_KINDS]
            found, listings = _lines_universes_from_db(engine, names)
            universes = {**found, **universes}
        missing = [
            _uni_key(r["spec"]["universe"])
            for r in screens
            if _uni_key(r["spec"]["universe"]) not in universes
        ]
        if missing:
            say(
                "The universes "
                + ", ".join(sorted(set(missing)))
                + " are not in screener.db; give --keys or run the service once."
            )
            return CANNOT
        ticks = read_recording(args.recording)
        first = next(ticks, None)
        if first is None:
            say(f"The recording {args.recording.name} holds no tick.")
            return CANNOT
        day = datetime.fromtimestamp(first[1] / 1000, IST).date()
        start = epoch_ms(day, 0)
        carried = _members_from_db(engine, screens, start) if engine is not None else {}
        stored = _record_from_db(engine, day, calendar) if engine is not None else {}
        if engine is not None:  # M9.1 D4
            keys = {m.key for members in universes.values() for m in members}
            stored["past"] = book_from(engine, keys, day_key(day))
        lines = asyncio.run(
            replay_day(
                itertools.chain([first], ticks),
                screens,
                universes,
                calendar,
                day=day,
                members=carried,
                listings=listings,
                stored=stored,
            )  # fmt: skip
        )
        for line in lines:
            say(line_words(line))
        say(f"{len(lines)} runs replayed from {args.recording.name}")
        if not args.compare:
            return CLEAN
        live = _runs_from_db(engine, screens, day_key(day))
        counting = frozenset(
            row["id"] for row in screens if events.reads_ex_dates(spec.compile_plan(row["spec"]))
        )
        explained, unexplained = compare(
            lines, live, counting, _carried_screens(engine, screens, start),
            _pauses_from_db(engine, day_key(day)),
            _screen_gaps(engine, screens, universes, day_key(day)),
            frozenset(r["id"] for r in screens if universe.after_the_close(r["spec"]["universe"])),
        )  # fmt: skip
        for text in explained:
            say("explained: " + text)
        for text in unexplained:
            say("DIFFERENT: " + text)
        if unexplained:
            say(f"Replay check: {len(unexplained)} difference(s) the marks do not explain.")
            return DIFFERENT
        say(
            f"Replay check: {len(lines)} runs compared, all match"
            + (f" ({len(explained)} explained)" if explained else "")
        )
        return CLEAN
    finally:
        if engine is not None:
            engine.dispose()


def _screens_from_db(engine, only: int | None) -> list[dict]:
    from sqlalchemy import text

    rows = []
    with engine.connect() as conn:
        for found in conn.execute(
            text(
                "SELECT id, version, name, spec, status, updated_at FROM screen "
                "WHERE principal = :p"
            ),
            {"p": OWNER},
        ).mappings():
            if found["status"] != "active" or (only is not None and found["id"] != only):
                continue
            rows.append({**dict(found), "spec": json.loads(found["spec"])})
    return rows


def _universes_from_db(engine, screens: Sequence[Mapping[str, Any]]) -> dict[str, Sequence[Member]]:
    from sqlalchemy import text

    out: dict[str, Sequence[Member]] = {}
    with engine.connect() as conn:
        for row in screens:
            name = _uni_key(row["spec"]["universe"])
            if name in out:
                continue
            found = (
                conn.execute(
                    text(
                        "SELECT key, symbol, exchange, segment, cas FROM universe_member WHERE universe = :u ORDER BY key"
                    ),
                    {"u": name},
                )
                .mappings()
                .all()
            )
            if found:
                out[name] = [
                    Member(r["key"], r["symbol"], r["exchange"], r["segment"], bool(r["cas"]))
                    for r in found
                ]
    return out


def _lines_universes_from_db(
    engine, names: Sequence[str]
) -> tuple[dict[str, Sequence[Member]], dict[str, Listing]]:
    """The indices and option windows the service followed for the screens' lines, as
    screener.db keeps them, with each member's listing (strike in paise, CE or PE)."""
    from sqlalchemy import text

    found: dict[str, Sequence[Member]] = {}
    listings: dict[str, Listing] = {}
    with engine.connect() as conn:
        for name in names:
            rows = (
                conn.execute(
                    text(
                        "SELECT key, symbol, exchange, segment, cas, strike, opt_type, expiry "
                        "FROM universe_member WHERE universe = :u ORDER BY key"
                    ),
                    {"u": name},
                )
                .mappings()
                .all()
            )
            if not rows:
                continue
            found[name] = [
                Member(r["key"], r["symbol"], r["exchange"], r["segment"], bool(r["cas"]))
                for r in rows
            ]
            for r in rows:
                kind = r["opt_type"] or ("INDEX" if r["segment"].endswith("_INDEX") else "")
                listings[r["key"]] = Listing(
                    r["symbol"], r["exchange"], r["key"], kind, strike=r["strike"]
                )
    return found, listings


def _pauses_from_db(engine, session: int) -> list[tuple[int, int | None]]:
    """The session's stretches the service did not see: its feed's and its own (the rows without
    an instrument; one instrument's own gap explains nothing here)."""
    from sqlalchemy import text

    with engine.connect() as conn:
        found = conn.execute(
            text("SELECT start, end FROM pause WHERE session = :s AND key IS NULL ORDER BY start"),
            {"s": session},
        ).all()
    return [(int(start), int(end) if end is not None else None) for start, end in found]


def _screen_gaps(
    engine,
    screens: Sequence[Mapping[str, Any]],
    universes: Mapping[str, Sequence[Member]],
    session: int,
) -> dict[int, list[tuple[int, int | None]]]:
    """By screen, the session's stretches the service did not follow the instruments the screen
    looks at (its universe and the indices and option windows its lines read): each instrument's
    own pause rows, those with a key. An instrument first followed after the open (the screener
    switched on late, the screen made or resumed later, a restart for an instrument the store held
    no bar of) has one from its session's start; one let go and followed again, one from the
    let-go. A row that closed where it began was no gap (bars.follow_from)."""
    from sqlalchemy import text

    with engine.connect() as conn:
        found = conn.execute(
            text(
                "SELECT key, start, end FROM pause WHERE session = :s AND key IS NOT NULL "
                "ORDER BY start"
            ),
            {"s": session},
        ).all()
    by_key: dict[str, list[tuple[int, int | None]]] = {}
    for key, start, end in found:
        if end is not None and int(end) <= int(start):
            continue
        by_key.setdefault(key, []).append((int(start), int(end) if end is not None else None))
    out: dict[int, list[tuple[int, int | None]]] = {}
    for row in screens:
        read = chains.with_needs([(row["spec"]["universe"], spec.compile_plan(row["spec"]))])
        keys = {m.key for s in read for m in universes.get(chains.uni_key(s), ())}
        stretches = sorted((g for k in keys for g in by_key.get(k, ())), key=lambda g: g[0])
        if stretches:
            out[row["id"]] = stretches
    return out


def _carried_screens(engine, screens: Sequence[Mapping[str, Any]], start: int) -> frozenset[int]:
    """The screens that had a member before ``start`` (the replayed day's first moment): a
    membership row first seen before it, or an entry kept from before it (a member that left and
    came back on the replayed day has a row first seen that day), or a member the owner pinned
    or removed (a pinned one is kept through its misses, which the recording cannot say). A
    screen in its first day that he did not touch has none, whatever came and went that day."""
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    ids = {row["id"] for row in screens}
    found: set[int] = set()
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT DISTINCT screen_id FROM membership WHERE principal = :p "
                "AND (first_seen_at < :s OR pinned = 1 OR status = :d)"
            ),
            {"p": OWNER, "s": start, "d": mem.DISMISSED},
        ).all()
        found.update(row[0] for row in rows)
        try:  # the entry table came with step 6 (v0.18.0)
            rows = conn.execute(
                text("SELECT DISTINCT screen_id FROM entry WHERE candle_end < :s"), {"s": start}
            ).all()
            found.update(row[0] for row in rows)
        except SQLAlchemyError:
            pass
    return frozenset(found & ids)


def _record_from_db(engine, day: date, calendar) -> dict[str, Any]:
    """What a run of ``day`` reads from the day's closing record (M9.25), as the live source
    reads it at the day's start: the open interest of the session before, each underlying's
    stored monthly ATM IV and India VIX's closes before ``day`` (the newest 252, oldest first),
    and the nearest expiry's ATM IV of the session before. Empty for a file without the record's
    tables (a copy from before v0.20.0)."""
    from sqlalchemy import text
    from sqlalchemy.exc import SQLAlchemyError

    from .record import NEAR, UNDERLYINGS, measured

    today = day_key(day)
    before = previous_trading_day(day, calendar.is_trading_day)
    previous = day_key(before) if before else 0
    try:
        with engine.connect() as conn:
            oi = conn.execute(
                text("SELECT key, oi FROM oi_daily WHERE session = :s"), {"s": previous}
            ).all()
            nearest = conn.execute(
                text("SELECT key, oi FROM oi_daily WHERE key LIKE 'near:%' AND session < :s"),
                {"s": today},
            ).all()
            days = (
                conn.execute(
                    # every column: a copy from before v0.31.0 has no ``source``
                    text("SELECT * FROM iv_daily WHERE session < :s ORDER BY session DESC"),
                    {"s": today},
                )
                .mappings()
                .all()
            )
    except SQLAlchemyError:
        return {}
    by_name: dict[str, list] = {}
    for row in measured(days):  # what a run ranks on: never a day worked out from closing prices
        by_name.setdefault(row["underlying"], []).append(row)

    def series(rows, column) -> tuple[float, ...]:
        values = [float(r[column]) for r in rows if r[column] is not None][:252]
        return tuple(reversed(values))

    near: dict[str, list[int]] = {}
    for key, value in nearest:
        near.setdefault(key[len(NEAR) :], []).append(int(value))
    return {
        "prev_oi": {key: int(value) for key, value in oi if not key.startswith(NEAR)},
        "oi_history": {name: tuple(days) for name, days in near.items()},
        "iv_history": {name: series(rows, "atm_iv") for name, rows in by_name.items()},
        "vix_history": series(by_name.get(UNDERLYINGS[0], []), "vix"),
        "iv_before": {
            name: float(rows[0]["near_iv"])
            for name, rows in by_name.items()
            if rows and rows[0]["session"] == previous and rows[0]["near_iv"] is not None
        },
    }


def _members_from_db(
    engine, screens: Sequence[Mapping[str, Any]], start: int
) -> dict[int, dict[str, mem.Row]]:
    """Each screen's members at the day's start (``start``, epoch ms), from its membership rows:
    a row nothing touched today is as it was; one a run or the owner touched today is taken as
    matching at the start (its misses before today are not kept), or as dismissed. A row that
    entered today, or left before it, is no member at the start (release review MEDIUM-11)."""
    from sqlalchemy import text

    ids = {row["id"] for row in screens}
    out: dict[int, dict[str, mem.Row]] = {sid: {} for sid in ids}
    with engine.connect() as conn:
        found = conn.execute(
            text("SELECT * FROM membership WHERE principal = :p ORDER BY id"), {"p": OWNER}
        ).mappings()
        for row in found:
            if row["screen_id"] not in ids or row["first_seen_at"] >= start:
                continue
            if row["status"] == mem.EXITED and (row["exited_at"] or 0) < start:
                continue
            fields = {n: row[n] for n in mem.Row.__dataclass_fields__ if n in row.keys()}
            for flag in ("pinned", "added_by_screener", "in_list"):
                fields[flag] = bool(fields.get(flag))
            if row["updated_at"] >= start:  # touched today: how it stood this morning is not kept
                status = mem.DISMISSED if row["status"] == mem.DISMISSED else mem.ACTIVE
                fields.update(status=status, misses=0, missing_session=0, exited_at=None)
            out[row["screen_id"]][row["key"]] = mem.Row(**fields)
    return out


def _runs_from_db(engine, screens: Sequence[Mapping[str, Any]], session: int) -> list[dict]:
    """The live runs of the replayed day only: earlier days' runs are no difference."""
    from sqlalchemy import text

    ids = [row["id"] for row in screens]
    with engine.connect() as conn:
        found = (
            conn.execute(
                text(
                    "SELECT run_key, matched, entered, exited, marks, status, screen_id, "
                    "not_checked FROM run "
                    "WHERE principal = :p AND session = :s"
                ),
                {"p": OWNER, "s": session},
            )
            .mappings()
            .all()
        )
    out = []
    for row in found:
        if row["screen_id"] in ids:
            out.append({**dict(row), "marks": json.loads(row["marks"]) if row["marks"] else {}})
    return out


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
