"""Whether an exchange trades at the moment an alert comes (M12.1, C6). Pure.

The hours are never written here. They come in as two functions over OpenAlgo's market calendar
(``Desk.session``), the one the sandbox, the risk guard's daily limit and the charts read: NSE and
BSE cash to 15:30, NSE and BSE F&O to 15:45 (15:40 before 7 Dec 2026), MCX into the night, a
holiday with its name, and a special session with its own window (Muhurat on a Sunday).

A session's first moment is inside it and its last is not: at 09:15:00 NSE F&O trades, at 15:45:00
it is closed, as everywhere else in SUDARSHAN (``sudarshan/regimes.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sudarshan.instrument_session import IST, LOOK_AHEAD_DAYS

#: A day's trading window in epoch ms, or None on a day the exchange does not trade.
WindowOn = Callable[[date], "tuple[int, int] | None"]
#: The calendar's holiday for a day by its name, or None when it has none.
HolidayOn = Callable[[date], "str | None"]


@dataclass(frozen=True)
class Session:
    """One exchange at one moment. ``is_open`` None: the calendar could not be read."""

    exchange: str
    is_open: bool | None
    at_ms: int = 0
    opens_ms: int | None = None  # the day's own window, when it has one
    closes_ms: int | None = None
    next_open_ms: int | None = None  # the next session's start, while it is closed
    holiday: str = ""  # the calendar's name for today's holiday

    @property
    def ended(self) -> bool:
        """Closed because today's session is over."""
        return self.is_open is False and self.closes_ms is not None and self.at_ms >= self.closes_ms


def india(at_ms: int) -> datetime:
    return datetime.fromtimestamp(at_ms / 1000, IST)


def day_start_ms(at_ms: int) -> int:
    """The first moment of the India date ``at_ms`` falls on."""
    midnight = india(at_ms).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp() * 1000)


def session_at(exchange: str, at_ms: int, window_on: WindowOn, holiday_on: HolidayOn) -> Session:
    """The exchange at ``at_ms``. A window that runs past midnight (MCX at some Diwalis) belongs to
    the day it began on, so the day before is asked too."""
    day = india(at_ms).date()
    today = window_on(day)
    for span in (today, window_on(day - timedelta(days=1))):
        if span is not None and span[0] <= at_ms < span[1]:
            return Session(exchange, True, at_ms, *span)
    holiday = holiday_on(day) if today is None else None
    if today is None and holiday is None and day.weekday() < 5:
        # The calendar gives every ordinary weekday hours. None and no holiday is a read that
        # failed, never "closed": the calendar answers None for both.
        return Session(exchange, None, at_ms)
    return Session(
        exchange,
        False,
        at_ms,
        *(today or (None, None)),
        next_open_ms=_next_open(day, at_ms, window_on),
        holiday=holiday or "",
    )


def _next_open(day: date, at_ms: int, window_on: WindowOn) -> int | None:
    for ahead in range(LOOK_AHEAD_DAYS + 1):
        span = window_on(day + timedelta(days=ahead))
        if span is not None and span[0] > at_ms:
            return span[0]
    return None
