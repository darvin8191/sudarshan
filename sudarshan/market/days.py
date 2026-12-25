"""Which session's figures are due (D24): OpenAlgo's calendar, special sessions and holidays
included. Pure but for that one read, which a test replaces."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
#: How far back the last session is looked for (the longest closure is a few days).
LOOK_BACK_DAYS = 15
#: A session's figures are looked for from 18:00 on its day. Upstox's pages do not say when they
#: appear; NSE gives them out in the evening, and asked sooner nothing can be there.
DUE_FROM_MIN = 18 * 60


def cash_end(day: date) -> int | None:
    """When the cash market's session of a day ends (epoch ms); None when it does not trade."""
    from database.market_calendar_db import get_effective_session_window

    window = get_effective_session_window(day, "NSE")
    return int(window["end_ms"]) if window else None


def today_of(now_ms: int) -> date:
    return datetime.fromtimestamp(now_ms / 1000, IST).date()


def due_day(now_ms: int, end_of: Callable[[date], int | None] = cash_end) -> date | None:
    """The newest session whose figures may be out: today's from 18:00 (or its own end, for a
    session in the evening), else the one before. None when the calendar names no session (it
    cannot be read)."""
    day = today_of(now_ms)
    for _ in range(LOOK_BACK_DAYS + 1):
        end = end_of(day)
        evening = int(datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()) * 1000
        if end is not None and now_ms >= max(end, evening + DUE_FROM_MIN * 60_000):
            return day
        day -= timedelta(days=1)
    return None


def month_of(day: date) -> str:
    return day.isoformat()[:7]


def month_before(month: str) -> str:
    first = date(int(month[:4]), int(month[5:7]), 1)
    return month_of(first - timedelta(days=1))
