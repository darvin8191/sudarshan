"""What an instrument stood at a moment of the day: its price, open interest and running volume, from
the sealed 1-minute bars (M9.9). Pure.

The figures that compare "now" with some minutes ago read here: open interest since the open or
over the last 15, 30 or 60 minutes, a strike's own pace of trading. A moment is a minute's close,
and what the instrument stood at then is its last sealed bar that ended by it (an instrument that
did not trade since has not changed). Never a forming minute, never a frame older or newer than
the moment, so a late run and the replay check read what the run at the time would have read.

- ``at``: no bar by the moment is "not enough of today yet"; a pause over GAP_S (the feed's, the
  service's, or the stretch the screener did not follow this key) between the last trade read and
  the moment means nobody saw what it stood at then: PAUSED, never the figure from before it.
- ``opening``: the first minute it traded in today, when that minute ended within
  ``OPEN_WITHIN_MS`` of the open. Open interest at the open is what the first trades leave it at;
  a strike first followed, or first traded, later in the day has no such figure and says so. A
  pause inside those first minutes changes nothing: the figure read is still one of them.
- ``pair``: the two ends of a window, ("open",) or ("minutes", n), at a run's boundary.
- ``oi_at``: a contract's open interest at a moment, one that has not traded today included.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

from sudarshan.alerts.market.clock import Market, paused_during, within
from sudarshan.alerts.market.sessions import Session, segment_of

from .bars import MINUTE_MS, Bar, Bars
from .types import NO_CANDLE, NO_DATA, NOT_FROM_OPEN, PAUSED, SHORT_SPAN, WARMING, Why

#: "Since the open" reads the first minute an instrument traded in, by 09:20 at the latest.
OPEN_WITHIN_MS = 5 * MINUTE_MS


class Moment(NamedTuple):
    """An instrument at a minute's close, as its last trade by then left it."""

    #: The start of the bar read (epoch ms); its close may be earlier than the moment asked.
    start: int
    price: int  # paise
    #: -1: the feed has sent no open interest for it.
    oi: int
    #: The exchange's running volume of the day through it.
    volume: int
    #: The day's VWAP then (paise); 0: none (an index has none).
    vwap: int = 0


#: The two ends of a window: (then, now).
Pair = tuple[Moment, Moment]


def _moment(bar: Bar, cum: int) -> Moment:
    return Moment(bar.start, bar.c, bar.oi, cum, bar.atp)


def _grid(bars: Bars, key: str, market: Market) -> Session | None:
    grid = market.sessions.get(segment_of(key))
    return grid if grid is not None and bars.day == market.today else None


def at(bars: Bars, key: str, moment: int, market: Market) -> Moment | Why:
    """What ``key`` stood at ``moment`` (a minute's close, epoch ms), or why it is not known."""
    grid = _grid(bars, key, market)
    found = bars.last(key, moment, grid.start) if grid is not None else None
    if found is None:
        return Why(NO_CANDLE)
    bar, cum = found
    pauses = market.pauses + bars.gaps(key)
    since = max(bar.until, bar.start)
    if pauses and since < moment:
        if paused_during(within(pauses, grid.start, grid.end), since, moment):
            return Why(PAUSED, (moment - MINUTE_MS,))
    return _moment(bar, cum)


def opening(bars: Bars, key: str, market: Market) -> Moment | Why:
    """What ``key`` stood at the end of the first minute it traded in today."""
    grid = _grid(bars, key, market)
    found = bars.first(key) if grid is not None else None
    if found is None:
        return Why(NO_CANDLE)
    bar, cum = found
    if bar.end > grid.start + OPEN_WITHIN_MS:
        return Why(NOT_FROM_OPEN, (bar.start,))
    return _moment(bar, cum)


def pair(bars: Bars, key: str, window: tuple, boundary: int, market: Market) -> Pair | Why:
    """(then, now) of ``window`` for the run at ``boundary``."""
    now = at(bars, key, boundary, market)
    if isinstance(now, Why):
        return now
    if window[0] == "open":
        then = opening(bars, key, market)
        if isinstance(then, Moment) and then.start == now.start:  # nothing after that minute yet
            return Why(WARMING, (2, 1))
    else:
        then = at(bars, key, boundary - window[1] * MINUTE_MS, market)
        if isinstance(then, Why) and then.code == NO_CANDLE:
            first = bars.first(key)[0]
            return Why(SHORT_SPAN, (window[1], max(0, boundary - first.end) // MINUTE_MS))
    return then if isinstance(then, Why) else (then, now)


def oi_at(
    bars: Bars,
    key: str,
    moment: int,
    market: Market,
    frame: Mapping[str, Any] | None = None,
    before: int | None = None,
) -> int | Why:
    """The open interest of ``key`` at ``moment``. A contract that has not traded today still has
    one: what the feed's frame of today says; and one whose first trade came after the moment (a
    late run) stood then as it closed yesterday (``before``, the day's closing record)."""
    missing = Why(NO_DATA, ("oi",))
    found = at(bars, key, moment, market)
    if isinstance(found, Moment):
        return found.oi if found.oi > 0 else missing
    if found.code != NO_CANDLE:
        return found
    if bars.first(key) is not None:
        return before if before else missing
    oi = (frame or {}).get("oi")
    return int(oi) if oi else missing  # 0 is "not sent" on the feed


__all__ = ["OPEN_WITHIN_MS", "Moment", "Pair", "at", "oi_at", "opening", "pair"]
