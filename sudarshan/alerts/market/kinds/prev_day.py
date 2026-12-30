"""The previous session's high, low and close (M10.2 type 2b, kind ``prev_day``). Pure.

    high    the price trades above the previous session's high
    low     the price trades below the previous session's low
    close   the price crosses the previous close, above, below or either way

The previous session is the last trading day before today by the calendar every service uses, so on
a Monday it is Friday, and after a holiday the day before it. A Muhurat evening is a session like
any other, as it is a day candle on a chart. A session the calendar does not list (a special
Saturday missing from the day files) still leaves its day candle in the history: the level is
that candle's, the newest before today, and the words name the candle's own day, never the
calendar's older one (v0.26.0 review: "Fri 11 Dec's high" over Saturday's figure).

The high and the low are that day candle's, read from OpenAlgo's history from 09:05 each trading
day (warmup.py). Until it is read the alert waits in words and nothing fires. A stock whose last
close in the history is far from today's previous close is not judged that day: after a split or a
bonus the old high is another price's. The previous close comes with every tick (``cp``), the
figure behind each "change on the day" in the app, and needs no reading.

Equal is not a break: the high is broken at the first trade a paisa above it. The day's first
trade counts as coming from inside the range, so an open beyond the high or the low fires, as
"opened above". A high or a low broken before the alert was set (or changed, or resumed) that day
is not told: it waits for the price to come back and break again. A crossing of the previous close
is always counted from the day's first trade on, never at the open: every day opens on one side.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market.clock import GAP_MS, within
from sudarshan.alerts.market.grain import Grain, paise
from sudarshan.alerts.market.kindbase import (
    AT_CLOSE,
    CROSS,
    DAY,
    DIRECTIONS,
    DOWN,
    PER_CANDLE,
    REACH,
    UP,
    Compiled,
    Edges,
    Kind,
    SpecError,
)
from sudarshan.alerts.market.past import _day
from sudarshan.alerts.market.sessions import AUCTION_SEGMENTS, day_key, key_day
from sudarshan.alerts.market.wording import (
    amount,
    auction_close,
    close_detail,
    close_lead,
    hm,
    session_before,
)

NAME = "prev_day"
HIGH, LOW, CLOSE = "high", "low", "close"
#: The auction's price is the official close: it can break a high as a trade does (book.py).
LAST_VALUES = True
#: The day candle has not been read yet.
WAITING_DAY = "waiting_prev_day"
#: No previous close has come with a tick yet (conditions.WAITING_CLOSE, with the same words).
WAITING_CLOSE = "waiting_close"
MISMATCH = "prev_day_mismatch"
#: Past this many percent apart the history's last close is not today's previous close.
APART = 5
UNREAD = WAITING_DAY
#: What a fire's words add: the day's first trade was already beyond the level.
OPENED = "opened"


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    params = params if isinstance(params, Mapping) else {}
    what = params.get("what")
    if what not in (HIGH, LOW, CLOSE):
        raise SpecError("what", "Pick the previous day's high, its low or its close.")
    if what != CLOSE:
        return {"what": what}
    direction = params.get("direction")
    if direction not in DIRECTIONS:
        raise SpecError("direction", "Pick the way: crosses above, crosses below or either way.")
    return {"what": what, "direction": direction}


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    if params["what"] == CLOSE:
        return Compiled(CROSS, DIRECTIONS[params["direction"]], extra=(CLOSE,))
    return Compiled(REACH, UP if params["what"] == HIGH else DOWN, extra=(params["what"],))


KIND = Kind(
    check,
    compile_,
    lambda p: "Crosses the previous close"
    if p["what"] == CLOSE
    else f"Breaks the previous day's {p['what']}",
    PER_CANDLE,
    DAY,
)


def needs(alert) -> tuple[int, int] | None:
    """The previous session's day candle; none for the close, which comes with every tick."""
    return None if alert.cond.extra[0] == CLOSE else (0, 1)


class Level(NamedTuple):
    """Today's level, kept for the session."""

    session: int
    #: The read of the history it comes from (past.Past.stamp).
    stamp: int
    paise: int
    #: The side this alert's first trade today stood on, when that trade is not to be told: it was
    #: set, changed or resumed inside today's session. None: the first trade is told.
    first: int | None
    #: What the words of a fire on the first trade add: OPENED, or from when it was checked today,
    #: when that was after the open.
    mark: str | int | None
    #: The day the level's candle is of (YYYYMMDD) when it is newer than the calendar's previous
    #: trading day: a session the calendar does not list. None: the calendar's day is the candle's.
    of: int | None = None


def edges(alert, state, frame, value: int, at: int, market, past):
    """The price against the level the previous session left."""
    what, today = alert.cond.extra[0], market.today
    level = state.derived
    held = level.__class__ is Level and level.session == today
    if what == CLOSE:
        close = paise(frame.get("cp"), alert.per)
        if close is None:
            return WAITING_CLOSE
        if not held:
            level = Level(today, 0, close, _side(value, close, close), None)
        return _against(alert, state, value, level._replace(paise=close) if
                        level.paise != close else level, market)  # fmt: skip
    stamp = past.stamp(alert.key, 0, alert.grid, market)
    if stamp is None:
        return WAITING_DAY
    if not held or level.stamp != stamp:
        level = _read(alert, frame, value, at, market, past.read(alert.key, 0),
                      level if held else None)  # fmt: skip
        if level.__class__ is not Level:
            return level
    return _against(alert, state, value, level, market)


def _read(alert, frame, value: int, at: int, market, read, held: Level | None):
    """Today's level from the day candle, or what the alert waits for."""
    if alert.segment in AUCTION_SEGMENTS:
        close = paise(frame.get("cp"))
        if close is None:
            return WAITING_CLOSE
        if abs(read.bars[-1].close - close) * 100 > close * APART:
            return MISMATCH
    bar, opens = read.bars[-1], market.sessions[alert.grid].start
    high = alert.cond.extra[0] == HIGH
    level = bar.high if high else bar.low
    of = _own_day(alert, bar, market)
    if held is not None:  # read again inside the session: what the first trade was stays
        return held._replace(stamp=read.at, paise=level, of=of)
    if alert.since is not None and alert.since > opens:
        up, down = (level + 1, level) if high else (level, level - 1)
        return Level(market.today, read.at, level, _side(value, up, down), None, of)
    since = max([read.at, *(
        pause.end or at for pause in within(market.pauses, opens, at)
        if (pause.end or at) - pause.start > GAP_MS
    )])  # fmt: skip
    return Level(market.today, read.at, level, None, since if since > opens else OPENED, of)


def _own_day(alert, bar, market) -> int | None:
    """The day candle's own day when it is not the calendar's previous trading day: a newer one, or,
    on MCX, the day before an evening alone that left no day candle (days.Days.whole_before)."""
    own, before = day_key(_day(bar.start)), market.before(alert.grid)
    return own if before and own != before else None


def _side(value: int, up: int, down: int) -> int:
    return -1 if value < up else (1 if value > down else 0)


def _against(alert, state, value: int, level: Level, market) -> Edges:
    what, at = alert.cond.extra[0], level.paise
    up, down = {HIGH: (at + 1, at), LOW: (at, at - 1), CLOSE: (at, at)}[what]
    fresh = state.side is None or state.session != market.today
    figure = (at, level.of or market.before(alert.grid), level.mark if fresh else None)
    return Edges(value, up, down, level, at, figure=figure, before=level.first)


def settle(alert, fire):
    """The level a fire is told and logged with is the high or the low itself, not the paisa
    beyond it that broke it."""
    return fire._replace(level=fire.figure[0])


# ---- the words ---------------------------------------------------------------------------------


def _of(alert, fire, today: date) -> str:
    """"yesterday's high ₹812.40", or on a Monday "Fri 4 Dec's high ₹812.40"."""
    level, previous, _ = fire.figure
    whose = session_before(key_day(previous), today) if previous else "the previous day's"
    return f"{whose} {alert.cond.extra[0]} {amount(alert, level)}"


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('SBIN broke yesterday's high ₹812.40', 'now ₹812.55')."""
    mark, of = fire.figure[2], _of(alert, fire, today)
    way = "above" if fire.direction == UP else "below"
    value = amount(alert, fire.value)
    closed = alert.frequency == AT_CLOSE
    broke = f"crossed {way}" if alert.cond.extra[0] == CLOSE else "broke"
    if fire.auction:
        lead, where, detail = auction_close(alert, fire, name, value)
        return f"{lead} {way if closed else broke} {of}{where}", detail
    if closed:
        return f"{close_lead(alert, name)} {way} {of}", close_detail(alert, fire, value)
    if mark == OPENED and fire.found_later is None:
        return f"{name} opened {way} {of}", f"first price {value}"
    late = isinstance(mark, int) and fire.found_later is None  # else its line names the pause
    return f"{name} {broke} {of}", f"now {value}" + (f" · first checked at {hm(mark)}" if late
                                                     else "")  # fmt: skip


def amounts(alert, fire) -> tuple[str, str]:
    return amount(alert, fire.value), amount(alert, fire.level)


def condition(alert) -> str:
    """"Breaks the previous day's high", 'Crosses above the previous close'."""
    params = alert.params
    if params["what"] != CLOSE:
        return f"Breaks the previous day's {params['what']}"
    way = {"above": " above", "below": " below"}.get(params["direction"], "")
    return f"Crosses{way} the previous close"


def today_words(alert, past, market, today: date) -> str | None:
    """"Today's level: ₹812.40, yesterday's high", once its day candle is read."""
    if needs(alert) is None or past.stamp(alert.key, 0, alert.grid, market) is None:
        return None
    bar, what = past.read(alert.key, 0).bars[-1], alert.cond.extra[0]
    previous = _own_day(alert, bar, market) or market.before(alert.grid)
    whose = session_before(key_day(previous), today) if previous else "the last"
    level = amount(alert, bar.high if what == HIGH else bar.low)
    return f"Today's level: {level}, {whose} {what}"


NOTES = {
    WAITING_DAY: "Waiting for the previous day's candle",
    WAITING_CLOSE: "Waiting for the previous close",
    MISMATCH: "Not checked today: the previous day's candle does not match today's previous close, "
    "as after a split or a bonus",
}
