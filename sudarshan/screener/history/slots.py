"""When past days may be read, and up to which session. Pure: the clock, the calendar and the
governor's bulk hours are arguments.

Every read here is bulk, which the governor refuses while the market needs Upstox (08:30 to 20
minutes after the F&O close: 16:05 from 7 Dec 2026, a special day by its own window). So there are
three moments, and none at night:

    evening   SETTLE_MIN after the bulk hours end (16:10) to 23:00: up to today's session
    morning   06:30 to the start of the bulk hours (08:30): what is still missing up to the
              session before today
    closed    06:30 to 23:00 on a day the exchange is closed: the same, up to the last session

``ends`` is when the slot is over; a pass that is not done by then goes on in the next one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, NamedTuple

from sudarshan.alerts.market.sessions import day_key, epoch_ms, key_day, previous_trading_day
from sudarshan.autologin.schedule import IST

EVENING, MORNING, CLOSED = "evening", "morning", "closed"
#: Minutes after the bulk hours end before the first read: the governor's own waiting calls first.
SETTLE_MIN = 5
OPENS_MIN, CLOSES_MIN = 6 * 60 + 30, 23 * 60
#: How far back the session before a day is looked for (the longest run of closed days is 5).
HORIZON_DAYS = 30


class Slot(NamedTuple):
    """A stretch in which past days may be read."""

    kind: str
    #: The session (YYYYMMDD) an instrument's days should be complete up to.
    target: int
    #: When it is over (epoch ms).
    ends: int

    @property
    def final(self) -> bool:
        """The last chance before the market opens: Upstox had the whole night to publish."""
        return self.kind != EVENING


def previous_session(calendar: Any, day) -> int | None:
    """The session before ``day`` (a date), or None when the calendar knows none."""
    found = previous_trading_day(day, calendar.is_trading_day, HORIZON_DAYS)
    return None if found is None else day_key(found)


def special(calendar: Any, session: int) -> bool:
    """Whether ``session`` trades by the extra-days file alone: a weekend or a holiday opened for
    its own window (a mock session, Muhurat trading). Upstox may give a day candle of such a
    session for the index and none for a share (settle.answered)."""
    day = key_day(session)
    if not calendar.is_trading_day(day):
        return False
    usual = getattr(calendar, "trades_anyway", None)
    return not usual(day) if usual is not None else day.weekday() >= 5


def slot_at(now: int, calendar: Any, hours: Any) -> Slot | None:
    """The slot ``now`` (epoch ms) falls in, or None. ``hours``: the governor's bulk hours
    (``sudarshan.feed.rest.MarketHours``: ``plan(day).spans`` in IST minutes)."""
    at = datetime.fromtimestamp(now / 1000, IST)
    day, minute = at.date(), at.hour * 60 + at.minute
    if not OPENS_MIN <= minute < CLOSES_MIN:
        return None
    before = previous_session(calendar, day)
    spans = hours.plan(day).spans if calendar.is_trading_day(day) else ()
    if not spans:
        return None if before is None else Slot(CLOSED, before, epoch_ms(day, CLOSES_MIN))
    if minute >= spans[-1][1] + SETTLE_MIN:
        return Slot(EVENING, day_key(day), epoch_ms(day, CLOSES_MIN))
    # the day's trading is still to come, or between two of its windows: what is missing before it
    ahead = [start for start, _ in spans if start > minute]
    inside = any(start <= minute < end + SETTLE_MIN for start, end in spans)
    if inside or not ahead or before is None:
        return None
    return Slot(MORNING, before, epoch_ms(day, ahead[0]))


__all__ = ["CLOSED", "EVENING", "MORNING", "Slot", "previous_session", "slot_at", "special"]
