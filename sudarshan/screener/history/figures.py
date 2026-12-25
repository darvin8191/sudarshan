"""What the days before today say: weekly candles, the levels of the week and the month before, the
52 weeks before today, and average turnover. Pure and exact: prices in paise, sums in whole
numbers, nothing rounded.

- A week runs Monday to Sunday and is named by its first session. A week the held days do not
  reach the start of is left out, never shown as a shorter one.
- ``previous_week`` and ``previous_month``: the last week and the last calendar month before
  today's that traded, known only when a usable day lies before them, so that their first
  session is known to be there.
- ``year_before``: the high and the low of the 52 weeks (364 days) before today, on the same
  condition. ``price.session_level`` widens them by today's.
- ``average_turnover``: close times volume, averaged over the last n candles, in rupees.

The functions take the engine's ``Series`` of day candles, oldest first, today's the last one.
"""

from __future__ import annotations

from datetime import timedelta
from fractions import Fraction
from typing import NamedTuple

import numpy as np

from sudarshan.alerts.market.sessions import day_key, key_day
from sudarshan.screener.types import DAY, NO_DATA, OLD_SHARES, PAST_DAYS, WARMING, WEEK, Series, Why

YEAR_DAYS = 364
#: The names the reasons carry (words.py says them).
LAST_WEEK, LAST_MONTH, LAST_YEAR = "last_week", "last_month", "last_year"
LEVELS = {
    "prev_week_high": (LAST_WEEK, "high"),
    "prev_week_low": (LAST_WEEK, "low"),
    "prev_week_close": (LAST_WEEK, "close"),
    "prev_month_high": (LAST_MONTH, "high"),
    "prev_month_low": (LAST_MONTH, "low"),
    "prev_month_close": (LAST_MONTH, "close"),
}


class Span(NamedTuple):
    """Days ``first`` to ``after`` (not included) of a series."""

    first: int
    after: int


def monday(session: int) -> int:
    """The Monday of a session's week, as YYYYMMDD."""
    day = key_day(session)
    return day_key(day - timedelta(days=day.weekday()))


def _month(session: int) -> int:
    return session // 100 * 100 + 1


def _span_before(days: Series, session: int, starts, name: str) -> Span | Why:
    """The days of the last period before ``session``'s; ``starts`` gives a session's period."""
    after = int(np.searchsorted(days.session, starts(session)))
    if not after:
        return Why(NO_DATA, (name,))
    first = int(np.searchsorted(days.session, starts(int(days.session[after - 1]))))
    return Span(first, after) if first else Why(NO_DATA, (name,))


def previous_week(days: Series, session: int) -> Span | Why:
    return _span_before(days, session, monday, LAST_WEEK)


def previous_month(days: Series, session: int) -> Span | Why:
    return _span_before(days, session, _month, LAST_MONTH)


def level(days: Series, span: Span, side: str) -> int:
    first, after = span
    if side == "high":
        return int(days.h[first:after].max())
    if side == "low":
        return int(days.l[first:after].min())
    return int(days.c[after - 1])


def year_before(days: Series, session: int) -> tuple[int, int] | Why:
    """(high, low) of the 52 weeks before ``session``."""
    since = day_key(key_day(session) - timedelta(days=YEAR_DAYS))
    first, after = (int(np.searchsorted(days.session, at)) for at in (since, session))
    if not first or first == after:
        return Why(NO_DATA, (LAST_YEAR,))
    return int(days.h[first:after].max()), int(days.l[first:after].min())


def other_shares(series: Series, first: int, after: int) -> Why | None:
    """Why the volumes of the candles ``[first, after)`` cannot be read together: one of them
    counts the shares of before a split."""
    if np.any(series.flags[max(first, 0) : after] & OLD_SHARES):
        return Why(PAST_DAYS, ("volume",))
    return None


def average_turnover(series: Series, index: int, n: int) -> Fraction | Why:
    """Close times volume over the ``n`` candles up to ``index``, averaged, in rupees."""
    if index + 1 < n:
        return Why(WARMING, (n, index + 1))
    close, volume = series.c[index - n + 1 : index + 1], series.v[index - n + 1 : index + 1]
    if int(close.max()) * int(volume.max()) * n >= 1 << 62:  # beyond any real market
        close, volume = close.astype(object), volume.astype(object)  # exact, only slower
    return Fraction(int((close * volume).sum()), 100 * n)


def weeks(days: Series, week: np.ndarray, boundary: int, week_end: int) -> Series:
    """The week candles of ``days``; ``week`` holds each day's Monday and ``week_end`` is when the
    last session of the week the boundary falls in ends (epoch ms). The first week is left out:
    nothing says that its first session is among the days. The last one is forming until its
    last session is over."""
    if days.tf != DAY:
        raise ValueError("weeks are built from day candles")
    if not len(days):
        return Series.of(WEEK, [])
    first = np.flatnonzero(np.diff(week, prepend=week[0] - 1))
    last = np.append(first[1:], len(week)) - 1
    end = days.end[last].copy()
    end[-1] = max(int(end[-1]), week_end)
    columns = (
        days.start[first], end, days.session[first], days.o[first],
        np.maximum.reduceat(days.h, first), np.minimum.reduceat(days.l, first), days.c[last],
        np.add.reduceat(days.v, first), days.oi[last], np.zeros(len(first), dtype=np.int64),
        np.bitwise_or.reduceat(days.flags, first),
    )  # fmt: skip
    kept = [column[1:] for column in columns]
    for column in kept:
        column.flags.writeable = False
    return Series(WEEK, *kept, forming=len(first) > 1 and int(end[-1]) > boundary)


__all__ = [
    "LAST_MONTH", "LAST_WEEK", "LAST_YEAR", "LEVELS", "Span", "average_turnover", "level",
    "monday", "other_shares", "previous_month", "previous_week", "weeks", "year_before",
]  # fmt: skip
