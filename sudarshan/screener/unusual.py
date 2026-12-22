"""Unusual option activity (M9.11): how many times its own usual pace a strike traded just now. Pure.

The definition, which the phone says where the figure is picked (``catalog.OPT["unusual"].about``):

    the strike's volume of the last 15 minutes / an average 15 minutes of the hour before them

It is 0, nothing unusual, unless three things hold too:

1. **Enough money.** At least ``MIN_VALUE`` (1 crore rupees) of premium changed hands in those 15
   minutes, each minute's volume at its own close. A far strike that trades 200 lots after 20 is
   ten times its pace and means nothing.
2. **More volume than open interest.** The day's volume is above the strike's open interest: more
   has traded than there are positions, so it is not the usual turnover of what is held.
3. **Not the whole chain.** Its pace is at least ``TIMES_BESIDE`` (2) times that of the strikes on
   each side of it: the middle one of the ``BESIDE`` (3) nearest below it, and of the 3 above it,
   call with call. News, the last half hour and the afternoon before an expiry speed up every
   strike together. An index that moves carries the trading to the strikes it reaches, each one
   faster than the last, so on one side of any of them the strikes are faster still. None of it is
   counted. The outermost strike of the window has one side only, and is held against the fastest
   on it.

**When it is not judged.** Before a strike has 75 minutes of the day behind it (10:30 at the
earliest): the pace is measured against an hour, and that hour then holds the rush of the open, so
the open can only hide something, never invent it. On the day the strike expires, when a strike's
volume is many times its usual all day. When prices did not reach the screener in the last 15
minutes, or fewer than ``ENOUGH_BESIDE`` strikes beside it are known. Each is "Not checked" with
its reason, never a 0.

The volumes are the exchange's own running totals at three moments (``moments.at``), so a pause
inside the hour changes nothing. A strike that did not trade in the hour before has no pace to
measure against; it reads ``MOST`` (99), as every pace above it does. The figure is cut to one
decimal, so it is never shown, or matched, above what it is.

Thresholds are fixed here, not settings of a screen: the screen picks how many times its pace is
unusual (the ready-made one says 3). One window of strikes is worked out once a run (``of_window``).
"""

from __future__ import annotations

from collections.abc import Iterable
from fractions import Fraction
from statistics import median_high
from typing import Any, NamedTuple

from sudarshan.alerts.market.clock import Market, paused_during, within

from . import events, moments
from .bars import MINUTE_MS, Bars
from .types import EXPIRY_DAY, NEAR_STRIKES, NO_CANDLE, NO_DATA, PAUSED, SHORT_SPAN, Why

#: The minutes judged, and the ones before them they are measured against.
RECENT_MIN, HOUR_MIN = 15, 60
NEED_MIN = RECENT_MIN + HOUR_MIN
#: The least premium traded in the minutes judged: 1 crore rupees, in paise.
MIN_VALUE = 10**9
#: The strikes beside it that are looked at, each side; how many must be known; and by how many
#: times the strike must outrun the middle one.
BESIDE, ENOUGH_BESIDE, TIMES_BESIDE = 3, 3, 2
#: The most a pace reads, and what a strike silent through the hour before reads.
MOST = Fraction(99)


class Pace(NamedTuple):
    """One strike at a moment: its pace, and what the two floors ask."""

    times: Fraction
    #: Premium traded in the minutes judged (paise).
    value: int
    #: The day's volume and the open interest, both in shares.
    volume: int
    oi: int


def _volume(bars: Bars, key: str, at: int, opened: int, market: Market) -> int | Why:
    """The day's running volume of ``key`` at ``at``: 0 at the open (``opened``), and before its
    first bar what that bar's own total leaves (a strike first followed at 09:16 is known from
    then); not known for a moment before the screener followed a strike that had already traded."""
    if at <= opened:
        return 0
    found = moments.at(bars, key, at, market)
    if isinstance(found, moments.Moment):
        return found.volume
    first = bars.first(key)
    if found.code != NO_CANDLE or first is None:
        return found
    bar, total = first
    before = max(0, total - bar.v)
    return before if not before or at == bar.start else Why(SHORT_SPAN, (NEED_MIN, 0))


def pace(bars: Bars, key: str, at: int, market: Market) -> Pace | Why:
    """How fast ``key`` traded in the 15 minutes up to ``at``, against the hour before."""
    session = market.sessions.get(moments.segment_of(key))
    if session is None or bars.day != market.today:
        return Why(NO_CANDLE)
    recent, hour = at - RECENT_MIN * MINUTE_MS, at - NEED_MIN * MINUTE_MS
    if hour < session.start:
        return Why(SHORT_SPAN, (NEED_MIN, max(0, at - session.start) // MINUTE_MS))
    pauses = market.pauses + bars.gaps(key)
    if pauses and paused_during(within(pauses, session.start, session.end), recent, at):
        return Why(PAUSED, (recent,))
    now = moments.at(bars, key, at, market)
    if isinstance(now, Why):
        return now
    if now.oi < 0:
        return Why(NO_DATA, ("oi",))
    before = [_volume(bars, key, moment, session.start, market) for moment in (recent, hour)]
    for found in before:
        if isinstance(found, Why):
            if found.code == SHORT_SPAN:  # it is followed for less than the time asked
                since = bars.first(key)[0].start
                return Why(SHORT_SPAN, (NEED_MIN, max(0, at - since) // MINUTE_MS))
            return found
    then, start = before
    traded, usual = now.volume - then, Fraction((then - start) * RECENT_MIN, HOUR_MIN)
    if traded <= 0:
        times = Fraction(0)
    else:
        times = min(MOST, Fraction(traded) / usual) if usual > 0 else MOST
    return Pace(times, bars.value(key, recent, at), now.volume, now.oi)


def of_window(
    rows: Iterable[Any], at: int, bars: Bars, market: Market
) -> dict[str, Fraction | Why]:
    """The unusual activity of every strike of one followed window (rows with ``symbol``, ``key``,
    ``kind`` CE or PE and ``strike``) at the minute's close ``at``, by key."""
    out: dict[str, Fraction | Why] = {}
    sides: dict[str, list[tuple[int, str]]] = {"CE": [], "PE": []}
    for row in rows:
        if row.kind not in sides or row.strike is None:
            continue
        if events.expiry_of_symbol(row.symbol) == market.today:
            out[row.key] = Why(EXPIRY_DAY)
        else:
            sides[row.kind].append((row.strike, row.key))
    for strikes in sides.values():
        keys = [key for _, key in sorted(strikes)]
        paces = [pace(bars, key, at, market) for key in keys]
        for i, (key, own) in enumerate(zip(keys, paces, strict=True)):
            below, above = (
                [p.times for p in part if isinstance(p, Pace)]
                for part in (paces[max(0, i - BESIDE) : i], paces[i + 1 : i + 1 + BESIDE])
            )
            out[key] = _figure(own, below, above)
    return out


def _figure(own: Pace | Why, below: list[Fraction], above: list[Fraction]) -> Fraction | Why:
    if isinstance(own, Why):
        return own
    if own.value < MIN_VALUE or own.volume <= own.oi:
        return Fraction(0)
    beside = below + above
    if len(beside) < ENOUGH_BESIDE:
        return Why(NEAR_STRIKES)
    against = max(median_high(below), median_high(above)) if below and above else max(beside)
    if own.times < TIMES_BESIDE * against:
        return Fraction(0)
    return Fraction(int(own.times * 10), 10)


__all__ = ["HOUR_MIN", "MIN_VALUE", "MOST", "NEED_MIN", "Pace", "RECENT_MIN", "of_window", "pace"]
