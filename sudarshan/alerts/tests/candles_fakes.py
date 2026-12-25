"""History rows as OpenAlgo's /api/v1/history sends them, and a Book fed candle by candle."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sudarshan.alerts.market import clock, past, sessions, spec
from sudarshan.alerts.market.book import Book
from sudarshan.autologin.schedule import IST

#: Tuesday; Monday 7 Dec 2026 is the session before it.
DAY = date(2026, 12, 8)
BEFORE = date(2026, 12, 7)
SHARE = {"instrument_key": "NSE_EQ|INE155A01022", "symbol": "TATAMOTORS", "exchange": "NSE",
         "tick_size": "0.05"}  # fmt: skip
INDEX = {"instrument_key": "NSE_INDEX|Nifty 50", "symbol": "NIFTY", "exchange": "NSE_INDEX"}
FUTURE = {"instrument_key": "NSE_FO|52001", "symbol": "NIFTY29DEC26FUT", "exchange": "NFO",
          "tick_size": "0.1", "expiry": "2026-12-29"}  # fmt: skip


def at(hour: int, minute: int, second: float = 0, day: date = DAY) -> int:
    moment = datetime(day.year, day.month, day.day, hour, minute, tzinfo=IST)
    return int(moment.timestamp() * 1000) + round(second * 1000)


def weekdays_before(day: date, count: int, holidays=()) -> list[date]:
    """The ``count`` trading days before ``day``, oldest first."""
    found = []
    while len(found) < count:
        day -= timedelta(days=1)
        if day.weekday() < 5 and day not in holidays:
            found.append(day)
    return found[::-1]


def row(start_ms: int, close: float, high: float | None = None, low: float | None = None,
        volume: float = 1000) -> dict:  # fmt: skip
    return {"timestamp": start_ms // 1000, "open": close, "high": high or close,
            "low": low or close, "close": close, "volume": volume, "oi": 0}  # fmt: skip


def day_row(day: date, close: float, high=None, low=None, volume=1000) -> dict:
    """A daily row: OpenAlgo stamps it at the date's midnight UTC, 05:30 here."""
    return row(at(5, 30, day=day), close, high, low, volume)


def minute_rows(minutes: int, closes, last_day: date = BEFORE, segment: str = "NSE_EQ") -> list:
    """``closes`` as the last candles up to ``last_day``'s last one, on the session's own grid."""
    rows, day, left = [], last_day, list(closes)
    while left:
        start, end = sessions.hours(segment, day=day)
        starts = list(range(start, end, minutes))
        while starts and left:
            rows.append(row(at(0, 0, day=day) + starts.pop() * 60_000, left.pop()))
        day = weekdays_before(day, 1)[0]
    return rows[::-1]


def read(rows, minutes: int = 15, now: int = 0, count: int = 10, segment: str = "NSE_EQ",
         today: date = DAY, previous: date = BEFORE, asked: date | None = None,
         window_of=lambda day: None) -> past.Read:  # fmt: skip
    return past.read_of(rows, segment=segment, minutes=minutes, count=count, today=today,
                        at=now or at(9, 5, day=today), previous=sessions.day_key(previous),
                        asked_from=asked or today - timedelta(days=30), window_of=window_of)  # fmt: skip


def alert(params: dict, kind: str = "indicator", instrument=SHARE, id_: int = 1, set_at: int = 0,
          **fields) -> spec.Alert:  # fmt: skip
    now = set_at or at(9, 0)
    made = spec.check(instrument | {"kind": kind, "params": params} | fields, now)
    return spec.Alert.of(made | {"id": id_, "version": 1, "status": "active", "updated_at": now})


class Day:
    """One day's Book: trades in, outcomes kept, the clock run when asked."""

    def __init__(self, *alerts, day: date = DAY, previous: date = BEFORE, cas=()):
        self.day, self.previous, self.cas = day, previous, frozenset(cas)
        self.book, self.pauses, self.told, self.ltq = Book(), (), [], 0
        self.alerts = {one.id: one for one in alerts}
        for one in alerts:
            self.book.put(one)

    def market(self, now: int) -> clock.Market:
        found = sessions.sessions_of(self.day, trading_day=True)
        return clock.Market(sessions.day_key(self.day), found, sessions.day_key(self.previous),
                            feed=clock.Feed("connected", True, now), pauses=self.pauses,
                            auction=self.cas)  # fmt: skip

    def give(self, key: str, minutes: int, one: past.Read) -> None:
        ended = [p.end for p in self.pauses if p.end is not None]
        self.book.past.give(key, minutes, one, max(ended, default=0))

    def trade(self, price: float, now: int, key: str = SHARE["instrument_key"], **more):
        self.ltq += 1
        frame = {"key": key, "ltp": price, "ltt": now, "ltq": self.ltq, "ts_recv": now} | more
        out = list(self.book.on_tick(frame, now, self.market(now)).outcomes)
        self.told += out
        return out

    def clock(self, now: int):
        out = self.book.on_clock(now, self.market(now))
        self.told += out
        return out

    @property
    def fires(self) -> list:
        return [out.fire for out in self.told if out.fire is not None]
