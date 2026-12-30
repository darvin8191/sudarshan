"""India VIX's place in its own last year crosses a level (M10.2, D9, kind ``vix_rank``). Pure.

    rank         where India VIX sits between the year's lowest and highest close, 0 to 100
    percentile   the share of the year's closes that were below it, in percent

**Which year.** The closes of the last 252 sessions before today, from India VIX's day candles in
OpenAlgo's history, read from 09:05 each trading day (warmup.py). At least 60, or it has no place; the
words always say how many. The figures are the IV tab's own (frontend/src/sudarshan/options/volContext.ts):
the same whole numbers from the same cases (volContext.vectors.json).

**What is judged:** every value India VIX sends inside the index's session, at its own time, as a price
alert's is; its closing value after 15:30 as the day's last. Because the year is fixed for the day, a
whole rank or percentile is a range of India VIX itself: that is today's level, and the card says it
("Rank 80 today: India VIX from 18.42"). A crossing is a move from one side of the level to it or past it.

**The day's first value** is compared with yesterday's close, both against today's year: India VIX that
opens past the level is told, as "opened above". An alert set, changed or resumed inside today's
session takes its first value only as the side it stands on.

**Not judged**, and the card says which: until the closes are read; with fewer than 60; when every close
of the year is the same (no rank).

NIFTY's and BANKNIFTY's own IV rank is kinds/iv_rank.py, on the screener's record of their ATM IV.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market.clock import GAP_MS, within
from sudarshan.alerts.market.grain import Grain, rupees, to_decimal
from sudarshan.alerts.market.kindbase import (
    AT_CLOSE,
    CROSS,
    DIRECTIONS,
    ONCE,
    UP,
    Compiled,
    Edges,
    Kind,
    SpecError,
    Waiting,
)
from sudarshan.alerts.market.wording import amount, close_detail, close_lead, hm

NAME = "vix_rank"
#: India VIX as OpenAlgo's master names it.
SYMBOL, SEGMENT = "INDIAVIX", "NSE_INDEX"
RANK, PERCENTILE = "rank", "percentile"
#: An index's closing value can cross the level as its last trade does (book.py).
LAST_VALUES = True
#: Sessions in a year, and the fewest that place anything (volContext.ts).
YEAR_SESSIONS, MIN_SESSIONS = 252, 60

UNREAD = "vix_unread"
FEW = "vix_few"
FLAT = "vix_flat"
#: What a fire's words add: the day's first value was already past the level.
OPENED = "opened"

NOT_VIX = "This is India VIX's own rank. Pick INDIAVIX, or NIFTY or BANKNIFTY for theirs."
LEVEL_WORDS = "Enter a whole number from 1 to 99."


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    params = params if isinstance(params, Mapping) else {}
    what = params.get("what", RANK)
    if what not in (RANK, PERCENTILE):
        raise SpecError("what", "Pick the rank or the percentile.")
    direction = params.get("direction")
    if direction not in DIRECTIONS:
        raise SpecError("direction", "Pick the way: crosses above, crosses below or either way.")
    level = to_decimal(params.get("level"))
    if level is None or level != int(level) or not 1 <= level <= 99:
        raise SpecError("level", LEVEL_WORDS)
    return {"what": what, "direction": direction, "level": int(level)}


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    return Compiled(CROSS, DIRECTIONS[params["direction"]], extra=(params["what"], params["level"]))


def refuses(symbol: str, segment: str) -> str | None:
    return None if (symbol.strip().upper(), segment) == (SYMBOL, SEGMENT) else NOT_VIX


KIND = Kind(check, compile_, lambda p: f"India VIX's {p['what']}", ONCE, refuses=refuses)


def needs(alert) -> tuple[int, int] | None:
    """The day candles of the year before today."""
    return 0, YEAR_SESSIONS


# ---- the year ----------------------------------------------------------------------------------


class Year(NamedTuple):
    """The closes of the year in paise (hundredths of a point), lowest first."""

    closes: tuple[int, ...]

    @property
    def low(self) -> int:
        return self.closes[0]

    @property
    def high(self) -> int:
        return self.closes[-1]


def year_of(closes: Sequence[int]) -> Year | Waiting:
    """The last year of ``closes`` (paise, oldest first, today's left out); too few is no year."""
    year = [close for close in closes if close > 0][-YEAR_SESSIONS:]
    if len(year) < MIN_SESSIONS:
        return Waiting(FEW, len(year))
    return Year(tuple(sorted(year)))


def place(what: str, year: Year, value: int) -> int | None:
    """The whole rank or percentile of ``value`` (paise); no rank in a year whose high is its low.
    In floating point, step for step as the IV tab works it out."""
    if what == PERCENTILE:
        return _whole(bisect_left(year.closes, value) / len(year.closes) * 100)
    low, high = year.low / 100, year.high / 100
    if high <= low:
        return None
    return _whole(min(100.0, max(0.0, (value / 100 - low) / (high - low) * 100)))


def _whole(number: float) -> int:
    """JavaScript's Math.round of a number that is not below 0: a half goes up."""
    under = math.floor(number)
    return under + 1 if number - under >= 0.5 else under


def level_of(what: str, year: Year, level: int) -> tuple[int, int] | None:
    """(up, down): the lowest value (paise) placed at ``level`` or more, and the highest placed at
    ``level`` or less. A place never falls as the value rises, so each is found by halving."""
    if place(what, year, year.high) is None:
        return None

    def first(reached) -> int:
        low, high = 0, year.high + 1  # nothing is placed at 0; a paisa over the high is at 100
        while high - low > 1:
            middle = (low + high) // 2
            if reached(place(what, year, middle)):
                high = middle
            else:
                low = middle
        return high

    return first(lambda at: at >= level), first(lambda at: at > level) - 1


# ---- judged -------------------------------------------------------------------------------------


class Level(NamedTuple):
    """Today's level, kept for the session."""

    session: int
    #: The read of the history it comes from (past.Past.stamp).
    stamp: int
    year: Year
    up: int
    down: int
    #: The side that stands in for the value before this alert's first today: yesterday's close, or
    #: the first value itself when the alert was set, changed or resumed inside today's session.
    first: int
    #: What the words of a fire on the first value add: OPENED, or from when it was checked today,
    #: when that was after the open.
    mark: str | int | None


def edges(alert, state, frame, value: int, at: int, market, past):
    """India VIX against the level its last year puts there today."""
    stamp = past.stamp(alert.key, 0, alert.segment, market)
    if stamp is None:
        return UNREAD
    level = state.derived
    held = level.__class__ is Level and level.session == market.today
    if not held or level.stamp != stamp:
        level = _read(alert, value, at, market, past.read(alert.key, 0), level if held else None)
        if level.__class__ is not Level:
            return level
    fresh = state.side is None or state.session != market.today
    year = level.year
    figure = (place(alert.cond.extra[0], year, value), len(year.closes), year.low, year.high,
              level.mark if fresh else None)  # fmt: skip
    return Edges(value, level.up, level.down, level, price=value, figure=figure, before=level.first)


def _read(alert, value: int, at: int, market, read, held: Level | None):
    """Today's level from the day candles, or what the alert waits for."""
    what, wanted = alert.cond.extra
    closes = [bar.close for bar in read.bars]
    year = year_of(closes)
    if year.__class__ is not Year:
        return year
    found = level_of(what, year, wanted)
    if found is None:
        return FLAT
    up, down = found
    if held is not None:  # read again inside the session: what the first value was stays
        return held._replace(stamp=read.at, year=year, up=up, down=down)
    opens = market.sessions[alert.segment].start
    if alert.since is not None and alert.since > opens:
        return Level(market.today, read.at, year, up, down, _side(value, up, down), None)
    since = max([read.at, *(
        pause.end or at for pause in within(market.pauses, opens, at)
        if (pause.end or at) - pause.start > GAP_MS
    )])  # fmt: skip
    return Level(market.today, read.at, year, up, down, _side(closes[-1], up, down),
                 since if since > opens else OPENED)  # fmt: skip


def _side(value: int, up: int, down: int) -> int:
    return -1 if value < up else (1 if value > down else 0)


def settle(alert, fire):
    return fire


# ---- the words ---------------------------------------------------------------------------------


def points(paise: int) -> str:
    """'18.42'."""
    return str(rupees(paise))


def _of(sessions: int, low: int, high: int) -> str:
    return f"of its last {sessions} sessions ({points(low)} to {points(high)})"


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('INDIAVIX rank crossed above 80', 'now 82 at 18.73 · of its last 252 sessions (10.12 to
    22.40)')."""
    what, level = alert.cond.extra
    place_, sessions, low, high, mark = fire.figure
    way = "above" if fire.direction == UP else "below"
    value, of = amount(alert, fire.value), _of(sessions, low, high)
    if alert.frequency == AT_CLOSE:
        lead = f"{close_lead(alert, name)} with its {what} {way} {level}"
        return lead, f"{place_}, {close_detail(alert, fire, value)} · {of}"
    if mark == OPENED and fire.found_later is None:
        return f"{name} {what} opened {way} {level}", f"first {place_} at {value} · {of}"
    late = isinstance(mark, int) and fire.found_later is None  # else its line names the pause
    first = f" · first checked at {hm(mark)}" if late else ""
    return f"{name} {what} crossed {way} {level}", f"now {place_} at {value} · {of}{first}"


def amounts(alert, fire) -> tuple[str, str]:
    return str(fire.figure[0]), str(alert.cond.extra[1])


def condition(alert) -> str:
    """'Rank in its last year crosses above 80'."""
    what, level = alert.cond.extra
    way = {"above": " above", "below": " below"}.get(alert.params["direction"], "")
    return f"{what.capitalize()} in its last year crosses{way} {level}"


def today_words(alert, past, market, today: date) -> str | None:
    """'Rank 80 today: 18.42 or more · of its last 252 sessions (10.12 to 22.40)'."""
    if past.stamp(alert.key, 0, alert.segment, market) is None:
        return None
    what, level = alert.cond.extra
    year = year_of([bar.close for bar in past.read(alert.key, 0).bars])
    found = level_of(what, year, level) if year.__class__ is Year else None
    if found is None:
        return None
    up, down = found
    where = {"above": f"{points(up)} or more", "below": f"{points(down)} or less"}.get(
        alert.params["direction"], f"{points(up)} to {points(down)}")  # fmt: skip
    return (
        f"{what.capitalize()} {level} today: {where} · {_of(len(year.closes), year.low, year.high)}"
    )


NOTES = {
    UNREAD: "Waiting for India VIX's daily closes of the last year",
    FEW: lambda n: (
        f"Not checking: India VIX's history has {n or 'no'} daily close{'' if n == 1 else 's'}, and its "
        f"place in the year needs {MIN_SESSIONS}"
    ),
    FLAT: "Not checking: India VIX's closes of the last year are all the same, so it has no rank",
}
