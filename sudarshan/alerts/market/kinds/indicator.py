"""Indicator alerts (M10.2 type 3, kind ``indicator``): EMA and RSI on candles. Pure.

    price_ema   the price crosses the EMA of ``length`` candles
    ema_ema     the EMA of ``length`` candles crosses the EMA of ``slow`` (the longer one)
    rsi         the RSI of ``length`` candles crosses ``level``

on 5, 15 and 60-minute candles and the day candle, judged only when the candle closes, never inside
it. The figures are indicators.py's, worked as TradingView's ta.ema and ta.rsi, over closed
candles from OpenAlgo's history and then those the ticks make (past.py).

A crossing is a chart's: "above" when this candle closes strictly above and the one before did
not, "below" when it closes strictly below and the one before did not (ta.crossover and
ta.crossunder). For either way a close exactly on the line counts as the side it came from. The
candle before is the alert's own last judged one while market alerts run; an alert that is new,
resumed or in its first candle of a day compares with the last closed candle behind it, so a cross
on the day's first candle is told, as on a chart. A candle a pause in checking touched is not
judged; the next one compares with the last one judged, and its line says it was seen after the
pause.

Until there are enough closed candles behind it the alert waits and nothing fires. Enough is
indicators.ema_enough and rsi_enough, or, for an instrument listed since, one more than the
indicator's own length: a chart starts from the same first candle then.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market import indicators
from sudarshan.alerts.market.clock import candle
from sudarshan.alerts.market.figures import snap
from sudarshan.alerts.market.grain import Grain, paise, to_decimal
from sudarshan.alerts.market.kindbase import (
    AT_CLOSE,
    CROSS,
    DAY,
    DIRECTIONS,
    DOWN,
    ONCE,
    UP,
    Compiled,
    Edges,
    Kind,
    SpecError,
    Waiting,
)
from sudarshan.alerts.market.sessions import AUCTION_SEGMENTS
from sudarshan.alerts.market.wording import amount, figure, hm

NAME = "indicator"
PRICE_EMA, EMA_EMA, RSI = "price_ema", "ema_ema", "rsi"
LAST_VALUES = True
#: Figures are compared as whole numbers of a millionth of a paisa (or of an RSI point).
SCALE = 1_000_000
RSI_LEVEL = (1, 99)
#: Not enough closed candles yet: the history is not read, or it holds too few (the detail is
#: then (candles there are, candles needed)).
WAITING_CANDLES = "waiting_candles"
#: A stock whose last close in the history is not today's previous close (a split or a bonus the
#: history was not adjusted for): judged on it, every EMA would be another price's.
MISMATCH = "candles_mismatch"
#: Past this many percent apart the two are not the same price.
APART = 5
UNREAD = WAITING_CANDLES


def _length(value: Any, field: str, low: int, high: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise SpecError(field, f"Pick {name} from {low} to {high} candles.")
    return value


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    params = params if isinstance(params, Mapping) else {}
    what = params.get("what", PRICE_EMA)
    if what not in (PRICE_EMA, EMA_EMA, RSI):
        raise SpecError("what", "Pick what to watch: the price and an EMA, two EMAs, or the RSI.")
    direction = params.get("direction")
    if direction not in DIRECTIONS:
        raise SpecError("direction", "Pick the way: crosses above, crosses below or either way.")
    low, high = indicators.EMA_LENGTHS
    if what == PRICE_EMA:
        length = _length(params.get("length", 20), "length", low, high, "an EMA length")
        return {"what": what, "direction": direction, "length": length}
    if what == EMA_EMA:
        length = _length(params.get("length", 9), "length", low, high, "the first EMA's length")
        slow = _length(params.get("slow", 21), "slow", low, high, "the second EMA's length")
        if length >= slow:
            raise SpecError(
                "length",
                "The first EMA must be the shorter one: give it a smaller length than the second.",
            )
        return {"what": what, "direction": direction, "length": length, "slow": slow}
    low, high = indicators.RSI_LENGTHS
    length = _length(params.get("length", 14), "length", low, high, "an RSI length")
    typed = params.get("level")
    snapped = snap("percent", str(typed) if type(typed) in (int, float) else typed)
    level = to_decimal(snapped)
    if level is None or not RSI_LEVEL[0] <= level <= RSI_LEVEL[1]:
        raise SpecError("level", f"Enter the RSI level, from {RSI_LEVEL[0]} to {RSI_LEVEL[1]}.")
    return {"what": what, "direction": direction, "length": length, "level": snapped}


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    level = int(to_decimal(params["level"]) * SCALE) if params["what"] == RSI else 0
    extra = (params["what"], params["length"], params.get("slow", 0), level)
    return Compiled(CROSS, DIRECTIONS[params["direction"]], extra=extra, closes=True)


KIND = Kind(
    check,
    compile_,
    lambda p: "an indicator",
    AT_CLOSE,
    15,
    frequencies=(AT_CLOSE, ONCE),
    frequency_words="An indicator is judged when its candle closes: choose At candle close or Once.",
    candles=(5, 15, 60, DAY),
    candle_words="Pick a candle of 5, 15 or 60 minutes, or Day.",
    closes=True,
)


def needs(alert) -> tuple[int, int] | None:
    """The closed candles it reads: (candle minutes, how many)."""
    what, length, slow, _ = alert.cond.extra
    count = indicators.rsi_need(length) if what == RSI else indicators.ema_need(max(length, slow))
    return alert.candle_min, count


class Behind(NamedTuple):
    """What stands behind one forming candle: the figures at the last closed one."""

    start: int
    #: The read of the history they come from (past.Past.stamp).
    stamp: int
    fast: float = 0.0
    slow: float = 0.0
    rsi: indicators.Rsi | None = None
    #: Where the last closed candle stood, as the alert's own direction counts it (``_edges``):
    #: -1 below, 1 above, 0 exactly on the line (either way only).
    side: int = 0


def edges(alert, state, frame, value: int, at: int, market, past):
    """The indicator with this price as the forming candle's close, and the line it crosses."""
    minutes, grid = alert.candle_min, market.sessions[alert.grid]
    start = candle(grid, minutes, min(at, grid.end - 1))[1]
    stamp = past.stamp(alert.key, minutes, alert.grid, market)
    if stamp is None:
        return WAITING_CANDLES
    behind = state.derived
    if behind.__class__ is not Behind or behind.start != start or behind.stamp != stamp:
        behind = _behind(alert, past, frame, start, stamp)
        if behind.__class__ is not Behind:
            return behind
    mine, line = _figures(alert, behind, value)
    a, b = round(mine * SCALE), round(line * SCALE)
    before = state.side if state.side is not None and state.session == market.today else None
    up, down = _edges(alert.cond.direction, a, b, behind.side if before is None else before)
    return Edges(a, up, down, behind, figure=(value, mine, line), before=behind.side)


def _behind(alert, past, frame, start: int, stamp: int):
    """The figures at the last closed candle, or what the alert waits for."""
    what, length, slow, _ = alert.cond.extra
    minutes = alert.candle_min
    read = past.read(alert.key, minutes)
    close = paise(frame.get("cp"), alert.per)
    if alert.segment in AUCTION_SEGMENTS and close and read.eve:
        if abs(read.eve - close) * 100 > close * APART:
            return MISMATCH
    closes, longest = past.closes(alert.key, minutes, start), max(length, slow)
    enough = indicators.rsi_enough(length) if what == RSI else indicators.ema_enough(longest)
    if read.short:  # no candle before these: a chart starts from the same first one
        enough = min(enough, longest + 1)
    if len(closes) < enough:
        return Waiting(WAITING_CANDLES, (len(closes), enough))
    if what == RSI:
        behind = Behind(start, stamp, rsi=indicators.rsi(closes, length))
        mine, line = behind.rsi.value, _level(alert)
    else:
        fast = indicators.ema(closes, length)
        behind = Behind(start, stamp, fast, indicators.ema(closes, slow) if slow else 0.0)
        mine, line = (fast, behind.slow) if what == EMA_EMA else (float(closes[-1]), fast)
    a, b = round(mine * SCALE), round(line * SCALE)
    up, down = _edges(alert.cond.direction, a, b, 0)
    return behind._replace(side=-1 if a < up else (1 if a > down else 0))


def _level(alert) -> float:
    return alert.cond.extra[3] / SCALE


def _figures(alert, behind: Behind, value: int) -> tuple[float, float]:
    """(what crosses, the line it crosses) with ``value`` as this candle's close."""
    what, length, slow, _ = alert.cond.extra
    if what == RSI:
        return indicators.rsi_next(behind.rsi, value, length).value, _level(alert)
    fast = indicators.ema_next(behind.fast, value, length)
    if what == EMA_EMA:
        return fast, indicators.ema_next(behind.slow, value, slow)
    return float(value), fast


def _edges(direction: int, a: int, b: int, before: int) -> tuple[int, int]:
    """The engine's edges for a chart's crossing of the line at ``b``: strictly above or strictly
    below it. Either way, a value exactly on the line stays on the side it came from."""
    if direction == UP or (direction != DOWN and a == b and before < 0):
        return b + 1, b
    if direction == DOWN or (a == b and before > 0):
        return b, b - 1
    return b, b


def settle(alert, fire):
    """The fire's value and level as the log keeps them, in paise (an RSI in hundredths)."""
    _, mine, line = fire.figure
    times = 100 if alert.params["what"] == RSI else 1
    return fire._replace(value=round(mine * times), level=round(line * times))


# ---- the words ---------------------------------------------------------------------------------


def _names(params: Mapping[str, Any]) -> tuple[str, str]:
    """('RSI 14', '70'), ('EMA 9', 'EMA 21') or ('Price', 'EMA 20')."""
    if params["what"] == RSI:
        return f"RSI {params['length']}", params["level"]
    if params["what"] == EMA_EMA:
        return f"EMA {params['length']}", f"EMA {params['slow']}"
    return "Price", f"EMA {params['length']}"


def _shown(alert, value: float) -> str:
    return amount(alert, round(value))


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('NIFTY EMA 9 crossed above EMA 21 on the 15-min candle', 'EMA 9 25,903.15, EMA 21
    25,899.40, close 25,910.00 (10:15 to 10:30)')."""
    price, mine, line = fire.figure
    params, day = alert.params, alert.candle_min == DAY
    way = "above" if fire.direction == UP else "below"
    first, second = _names(params)
    close = f"close {amount(alert, price)}"
    if day:
        close = f"last trade {amount(alert, price)}"
    if fire.auction:  # the closing auction's print, never passed off as an ordinary trade
        close = f"closing auction price {amount(alert, price)}"
    span = "" if day or fire.span is None else f" ({hm(fire.span[0])} to {hm(fire.span[1])})"
    if params["what"] == PRICE_EMA:
        title = f"{name} {'ended the day' if day else f'{alert.candle_min}-min candle closed'}"
        return f"{title} {way} {second}", f"{close}, {second} {_shown(alert, line)}{span}"
    title = f"{name} {first} crossed {way} {second} on the {_candle(alert)}"
    if params["what"] == RSI:
        return title, f"RSI {figure(mine)}, {close}{span}"
    detail = f"{first} {_shown(alert, mine)}, {second} {_shown(alert, line)}, {close}{span}"
    return title, detail


def _candle(alert) -> str:
    return "day candle" if alert.candle_min == DAY else f"{alert.candle_min}-min candle"


def amounts(alert, fire) -> tuple[str, str]:
    _, mine, line = fire.figure
    if alert.params["what"] == RSI:
        return str(figure(mine)), alert.params["level"]
    return _shown(alert, mine), _shown(alert, line)


def condition(alert) -> str:
    """'Price crosses above EMA 20 on 15-min candles', 'RSI 14 crosses below 30 on day candles'."""
    params = alert.params
    way = {"above": " above", "below": " below"}.get(params["direction"], "")
    first, second = _names(params)
    size = "day candles" if alert.candle_min == DAY else f"{alert.candle_min}-min candles"
    return f"{first} crosses{way} {second} on {size}"


def today_words(alert, past, market, today: date) -> str | None:
    """Nothing beside the condition: the line it crosses moves with every candle."""
    return None


def _waiting(detail) -> str:
    if not detail:
        return "Waiting for enough candles"
    have, need = detail
    return f"Waiting for enough candles: {have} of the {need} it needs so far"


NOTES = {
    WAITING_CANDLES: _waiting,
    MISMATCH: "Not checked: its earlier candles do not match today's previous close, as after a "
    "split or a bonus. They are read again on the next trading day",
}
