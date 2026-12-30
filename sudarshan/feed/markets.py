"""MCX and the currency segments: the days they trade, as Upstox's own calendar gives them (M10.2).

NSE's day files (sudarshan/autologin/schedule.py) say nothing of these markets. MCX opens for the
evening alone, from 17:00, on several of NSE's holidays; it closes on some days of its own; and the
currency segments close on days F&O trades. Upstox knows both:

    GET /v2/market/holidays               the year's days on which some exchange is closed or keeps
                                          other hours: the exchanges closed that day, and those open
                                          with their hours
    GET /v2/market/timings/YYYY-MM-DD     one day's hours, exchange by exchange

sudarshan-feed reads both with the Analytics Token (service.py): when a client first follows one of
these segments, and each morning before NSE's window while one does; never on a timer while the
markets trade, and never at all while nobody follows one. What they say of these three exchanges is
kept in ``$STATE_DIR/market_days.json``. The alerts read the same file (alerts/market/days.py), so
the socket and the alerts always go by one calendar.

What a day is, first match:

1. the hours read for that very day;
2. the year's list: closed, or the hours it gives (an evening alone, a morning alone);
3. a Saturday or a Sunday is closed;
4. any other day has the usual hours (alerts/market/evening.py).

With no list for the day's year, NSE's trading days are taken instead, and ``note`` says so: it is
wrong only on a day the two calendars differ, and /health and the alerts' page name it. An exchange
the list's row does not name keeps its usual hours: a market taken for open that is closed is only
quiet, one taken for closed that is open would leave an alert deaf.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from sudarshan.alerts.market import evening
from sudarshan.autologin.schedule import IST, TradingCalendar, union, window_text, with_margins

from .store import atomic_write_json

log = logging.getLogger("sudarshan.feed")

FILE = "market_days.json"
HOLIDAYS_PATH = "/v2/market/holidays"
TIMINGS_PATH = "/v2/market/timings/{day}"
#: The segments that keep a calendar of their own, and Upstox's name for the exchange of each.
EXCHANGE = {segment: exchange for exchange, segment in evening.EXCHANGES.items()}
SEGMENTS = frozenset(EXCHANGE)
#: A day of the list, or its hours, is kept this long: a year's list holds the days before it too.
KEEP_DAYS = 400
Span = tuple[int, int]  # IST minutes after midnight, [start, end)
Said = Mapping[str, "Span | None"]  # exchange -> its own hours that day, None: closed


class Unread(Exception):
    """Upstox's calendar could not be read; ``str()`` says why, in words."""


@dataclass(frozen=True)
class Kept:
    """The file as last read, published whole."""

    stamp: int | None = None
    #: When both were last read from Upstox (epoch seconds).
    read_at: float | None = None
    #: The years whose list is here.
    years: frozenset[int] = frozenset()
    days: Mapping[date, Said] = field(default_factory=dict)
    #: Days whose very hours were read.
    hours: Mapping[date, Mapping[str, Span]] = field(default_factory=dict)


def _date(text: object) -> date | None:
    try:
        return date.fromisoformat(text) if isinstance(text, str) and len(text) == 10 else None
    except ValueError:
        return None


def _span(item: object, day: date) -> Span | None:
    """An exchange's (start, end) on ``day`` from Upstox's epoch ms; None when they are not that
    day's. An end after midnight is midnight."""
    if not isinstance(item, Mapping):
        return None
    midnight = datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()
    found = []
    for name in ("start_time", "end_time"):
        value = item.get(name)
        try:
            found.append(int((float(value) / 1000 - midnight) // 60))  # type: ignore[arg-type]
        except (TypeError, ValueError, OverflowError):
            return None
    start, end = found[0], min(found[1], 24 * 60)
    return (start, end) if 0 <= start < end and found[1] <= 48 * 60 else None


def _rows(payload: object) -> list:
    data = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(data, list):
        raise Unread("Upstox answered without its calendar")
    return data


def read_holidays(payload: object) -> tuple[frozenset[int], dict[date, dict[str, Span | None]]]:
    """(the years covered, {day: {exchange: its own hours, or None for closed}}) of the year's list.
    Unread when it holds no day at all: a year has holidays."""
    years: set[int] = set()
    days: dict[date, dict[str, Span | None]] = {}
    for row in _rows(payload):
        day = _date(row.get("date")) if isinstance(row, Mapping) else None
        if day is None:
            continue
        years.add(day.year)
        said = days.setdefault(day, {})
        for name in row.get("closed_exchanges") or ():
            if name in evening.EXCHANGES:
                said.setdefault(name, None)
        for item in row.get("open_exchanges") or ():
            span = _span(item, day)
            if span is not None and item.get("exchange") in evening.EXCHANGES:
                said[item["exchange"]] = span  # open wins over closed, in whichever order they come
    if not years:
        raise Unread("Upstox's list of holidays was empty")
    return frozenset(years), {day: said for day, said in days.items() if said}


def read_timings(payload: object, day: date) -> dict[str, Span]:
    """{exchange: its hours on ``day``}; one that is not listed is simply not here."""
    found = {}
    for item in _rows(payload):
        span = _span(item, day)
        if span is not None and item.get("exchange") in evening.EXCHANGES:
            found[item["exchange"]] = span
    return found


class MarketDays:
    """The kept calendar; the file is read again when it changes (the alerts' side of it)."""

    def __init__(self, path: Path | None, nse: TradingCalendar):
        self.path, self.nse = path, nse  # no path: NSE's trading days for every day
        self._kept = Kept()

    def span(self, segment: str, day: date) -> Span | None:
        """What the segment's exchange trades on ``day``, in IST minutes; None: closed. The hours of
        its main contracts: ``evening.own_hours`` has a contract's own."""
        exchange = EXCHANGE.get(segment)
        if exchange is None:
            return None
        kept = self._read()
        read = kept.hours.get(day, {}).get(exchange)
        if read is not None:
            return read
        said = kept.days.get(day, {})
        if exchange in said:
            return said[exchange]
        trades = day.weekday() < 5 if day.year in kept.years else self.nse.is_trading_day(day)
        return evening.hours(segment, day) if trades else None

    def known(self, day: date) -> bool:
        """Whether ``day`` is on Upstox's calendar; False: NSE's trading days stand in for it."""
        kept = self._read()
        return day.year in kept.years or bool(kept.hours.get(day))

    @property
    def read_at(self) -> float | None:
        return self._read().read_at

    def note(self, day: date) -> str:
        """Which calendar ``day`` is on, for /health."""
        at = self.read_at
        if not self.known(day):
            return (
                "Upstox's calendar could not be read yet: MCX and currency are taken to trade on "
                "NSE's trading days"
            )
        if at is None:
            return "Upstox's calendar"
        return f"Upstox's calendar, read {datetime.fromtimestamp(at, IST):%Y-%m-%d %H:%M}"

    def keep(self, holidays: object, timings: object, day: date, now: float) -> str:
        """Upstox's two answers, checked, merged with what is kept and written; a sentence for the
        journal. ``timings`` None: only the list came. Raises Unread for a list that cannot be used
        (nothing changes) and OSError when the file cannot be written."""
        years, days = read_holidays(holidays)
        kept, since = self._read(), day - timedelta(days=KEEP_DAYS)
        merged = {d: dict(said) for d, said in kept.days.items()
                  if d.year not in years and d >= since}  # fmt: skip
        hours = {d: dict(each) for d, each in kept.hours.items() if d >= since}
        if timings is not None:
            hours[day] = read_timings(timings, day)
        merged |= days
        document = {
            "version": 1, "read_at": now, "years": sorted(kept.years | years),
            "days": {d.isoformat(): said for d, said in sorted(merged.items())},
            "hours": {d.isoformat(): each for d, each in sorted(hours.items())},
        }  # fmt: skip
        atomic_write_json(self.path, document)
        self._kept = Kept()  # read back as the alerts read it
        when, ahead = ", ".join(map(str, sorted(years))), sum(1 for d in days if d >= day)
        return f"{len(days)} days of their own in {when}, {ahead} to come"

    def _read(self) -> Kept:
        if self.path is None:
            return self._kept
        try:
            stamp = self.path.stat().st_mtime_ns
        except OSError:  # not there yet, or not to be read: what was read stays
            return self._kept
        if stamp != self._kept.stamp:
            try:
                self._kept = _parsed(json.loads(self.path.read_text(encoding="utf-8")), stamp)
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                log.warning("%s could not be read (%s); it is read again when it changes",
                            self.path, exc)  # fmt: skip
                self._kept = Kept(stamp, self._kept.read_at, self._kept.years, self._kept.days,
                                  self._kept.hours)  # fmt: skip
        return self._kept


def _parsed(data: Mapping, stamp: int) -> Kept:
    def spans(each: Mapping) -> dict[str, Span | None]:
        return {name: None if span is None else (int(span[0]), int(span[1]))
                for name, span in each.items() if name in evening.EXCHANGES}  # fmt: skip

    read_at = data.get("read_at")
    return Kept(
        stamp,
        float(read_at) if isinstance(read_at, int | float) else None,
        frozenset(int(year) for year in data.get("years", ())),
        {date.fromisoformat(d): spans(said) for d, said in data.get("days", {}).items()},
        {date.fromisoformat(d): {name: span for name, span in spans(each).items() if span}
         for d, each in data.get("hours", {}).items()},
    )  # fmt: skip


class OtherHours:
    """When the feed's socket is held for these segments, beside NSE's own window: their session on
    each day they trade, with the margins the feed keeps around NSE's (2 minutes before, 10 after),
    to midnight at the latest. ``segments`` is always those a client follows now: with none, every
    answer is no."""

    def __init__(self, days: MarketDays, usual: Span):
        self.days, self.usual = days, usual

    def session(self, segment: str, day: date) -> Span | None:
        """The longest of the segment's contracts' sessions that day."""
        span = self.days.span(segment, day)
        return None if span is None else evening.longest(segment, day, span)

    def spans(self, segments: Collection[str], day: date) -> tuple[Span, ...]:
        held = [with_margins(own, self.usual) for segment in segments
                if (own := self.session(segment, day)) is not None]  # fmt: skip
        return union(held)

    def open(self, segments: Collection[str], now: float) -> bool:
        day, minute = _clock(now)
        return any(start <= minute < end for start, end in self.spans(segments, day))

    def core_age(self, segments: Collection[str], now: float) -> float | None:
        """Seconds since the first of these markets that trade now opened; None when none does."""
        day, minute = _clock(now)
        opened = [own[0] for segment in segments
                  if (own := self.session(segment, day)) is not None and own[0] <= minute < own[1]]  # fmt: skip
        return now - epoch(day, min(opened)) if opened else None

    def next_open(self, segments: Collection[str], now: float) -> float | None:
        """When the socket is next held for one of them (epoch seconds), within two weeks."""
        today, _ = _clock(now)
        for offset in range(15 if segments else 0):
            day = today + timedelta(days=offset)
            for start, _ in self.spans(segments, day):
                if (opens := epoch(day, start)) > now:
                    return opens
        return None

    def describe(self, claimed: Mapping[str, int], now: float) -> dict:
        """/health's word on the segments followed (``claimed``: how many keys of each)."""
        day, _ = _clock(now)
        found = {}
        for segment, keys in sorted(claimed.items()):
            own = self.session(segment, day)
            found[segment] = {
                "keys": keys,
                "hours": None if own is None else window_text(own),  # None: closed today
                "trading": self.core_age((segment,), now) is not None,
            }
        return {"segments": found, "calendar": self.days.note(day)}


class Silence:
    """How long a socket is usually silent: the longest gap between two messages in the ten to twenty
    minutes before now. None until ten minutes have been seen."""

    SPAN_S = 600.0

    def __init__(self) -> None:
        self._since: float | None = None
        self._now = 0.0
        self._before: float | None = None

    def note(self, at: float, gap: float) -> None:
        """A message at ``at`` (monotonic), ``gap`` seconds after the one before it."""
        if self._since is None:
            self._since = at
        elif at - self._since >= self.SPAN_S:
            self._before, self._now, self._since = self._now, 0.0, at
        self._now = max(self._now, gap)

    @property
    def longest(self) -> float | None:
        return None if self._before is None else max(self._before, self._now)


def _clock(now: float) -> tuple[date, int]:
    at = datetime.fromtimestamp(now, IST)
    return at.date(), at.hour * 60 + at.minute


def epoch(day: date, minute: int) -> float:
    """``minute`` minutes after midnight IST on ``day``, in epoch seconds."""
    return datetime(day.year, day.month, day.day, tzinfo=IST).timestamp() + minute * 60
