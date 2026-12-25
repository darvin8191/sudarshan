"""Upstox's daily candles as whole, exact days, or why an answer cannot be used. Pure.

    GET /v3/historical-candle/{key}/days/1/{to}/{from}
      -> {"status": "success", "data": {"candles": [[time, open, high, low, close, volume, oi], ...]}}

newest first, the time the day's midnight in IST ("2026-12-22T00:00:00+05:30"). ``read`` turns it
into ``Day`` rows, oldest first, prices in paise:

- one row that cannot be read refuses the whole answer (``Unusable``): a day silently left out
  would shift every average and every "3 days ago" behind it;
- a day a share did not trade in (volume 0) is no candle, as on a chart; an index has no volume;
- the high and the low take in the open and the close, whatever order the closing auction's price
  reached Upstox in;
- a day after ``through`` (today, while it trades) is left out: a day counts once it is over;
- the newest ``keep`` days are kept.

``shorter`` says whether an answer reaches less far back than what is held: a half answer never
takes the place of a whole one.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import NamedTuple

from sudarshan.alerts.market.grain import paise
from sudarshan.alerts.market.sessions import day_key, key_day

#: Sessions kept an instrument: an EMA of 200 days is ready after 600 candles, and two and a half
#: years hold the 52 weeks before any of the last 100 days' runs.
KEEP_SESSIONS = 620
#: An answer that starts this many calendar days after what is held is a part of the history.
SHORTER_DAYS = 10
#: More rows than ten years of days is no answer to anything asked here.
ROWS_MAX = 4_000
VOLUME_MAX = 1 << 53


class Unusable(ValueError):
    """An answer that cannot be used; ``str()`` says why, in words for the journal."""


class Day(NamedTuple):
    """One session of one instrument, prices in paise."""

    session: int  # YYYYMMDD
    o: int
    h: int
    low: int
    c: int
    v: int


def _session(raw) -> int:
    if not isinstance(raw, str) or len(raw) < 10:
        raise Unusable("a day has no date")
    try:
        return day_key(date.fromisoformat(raw[:10]))
    except ValueError:
        raise Unusable("a day has a date that cannot be read") from None


def _volume(raw) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int | float) or not 0 <= raw < VOLUME_MAX:
        raise Unusable("a day has no volume")
    return round(raw)


def _day(row, index: bool) -> Day | None:
    if not isinstance(row, list | tuple) or len(row) < 6:
        raise Unusable("a day is cut off")
    session = _session(row[0])
    volume = _volume(row[5])
    if not index and volume == 0:
        return None
    prices = [paise(value) for value in row[1:5]]
    if any(price is None or price <= 0 for price in prices):
        raise Unusable("a day has no price")
    o, h, low, c = prices
    return Day(session, o, max(prices), min(prices), c, volume)


def read(payload, *, index: bool, through: int, keep: int) -> tuple[Day, ...]:
    """The answer's days up to the session ``through``, oldest first; ``Unusable`` when it is not
    whole. An answer with no candle at all gives none: the caller says what that means."""
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("candles") if isinstance(data, dict) else None
    if not isinstance(rows, list) or payload.get("status") != "success":
        raise Unusable("the answer holds no candles")
    if len(rows) > ROWS_MAX:
        raise Unusable("the answer holds more days than were asked for")
    found: dict[int, Day] = {}
    for row in rows:
        day = _day(row, index)
        if day is None or day.session > through:
            continue
        if found.setdefault(day.session, day) != day:
            raise Unusable("a day is given twice, differently")
    return tuple(found[session] for session in sorted(found))[-keep:]


def shorter(new: Sequence[Day], held_first: int | None) -> bool:
    """Whether ``new`` starts well after the first session held: a part, not the whole."""
    if held_first is None or not new:
        return held_first is not None and not new
    return (key_day(new[0].session) - key_day(held_first)).days > SHORTER_DAYS


__all__ = ["KEEP_SESSIONS", "Day", "Unusable", "read", "shorter"]
