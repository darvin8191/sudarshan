"""An index's put-call ratio crosses a level (M10.2, D9, kind ``pcr``). Pure.

**What is judged:** the open interest of the puts over that of the calls, of the 21 strikes nearest the
money of the index's nearest expiry (chain.py says which options, and when they count). **When:** once
a second inside the index's session, or, at candle close, on the last reading of the candle.

A crossing is a move from one side of the level to it or past it, between two readings of the same
strikes: the day's first reading, and the first after the strikes followed changed, only say on which side
it stands. One first seen after a stretch in which it was not checked says so.

So a ratio that is past the level already at such a first reading (the open, the strikes placed again, the
alert just set) is not told, and the card says so for as long as it stands past it (``standing``).

**Not judged**, and the card says which: before the options are looked up and each has sent its figures;
while one of the 42 has sent nothing for 10 minutes, or not since the price feed paused; with more than four
strikes without open interest; while the index has no fresh price.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sudarshan.alerts.market import chain
from sudarshan.alerts.market.grain import Grain, to_decimal
from sudarshan.alerts.market.kindbase import (
    AT_CLOSE,
    CROSS,
    DIRECTIONS,
    EITHER,
    ONCE,
    UP,
    Compiled,
    Edges,
    Kind,
    SpecError,
)
from sudarshan.alerts.market.wording import amount, close_lead, hm

NAME = "pcr"
#: Its readings are not trades: an index's closing value is no part of them.
LAST_VALUES = False
UNREAD, NOTES = chain.UNREAD, chain.NOTES
unread = chain.unread
#: The levels the form takes.
LOWEST, HIGHEST = Decimal("0.1"), Decimal(10)


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    params = params if isinstance(params, Mapping) else {}
    direction = params.get("direction")
    if direction not in DIRECTIONS:
        raise SpecError("direction", "Pick the way: crosses above, crosses below or either way.")
    level = to_decimal(params.get("level"))
    if level is not None:
        level = level.quantize(Decimal("0.01"), ROUND_HALF_UP)
    if level is None or not LOWEST <= level <= HIGHEST:
        raise SpecError("level", "Enter the put-call ratio, from 0.10 to 10.")
    return {"direction": direction, "level": str(level)}


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    edge = int(to_decimal(params["level"]) * chain.SCALE)
    return Compiled(CROSS, DIRECTIONS[params["direction"]], chain.SOURCE, extra=(edge,))


KIND = Kind(check, compile_, lambda p: "Put-call ratio", ONCE, refuses=chain.refuses)


def needs(alert) -> tuple[int, int] | None:
    return None


def edges(alert, state, frame, value: int, at: int, market, past):
    """The ratio now against the level, and whether it is of the strikes the last one was of."""
    why = chain.unread(alert, market)
    if why is not None:
        return why
    now, seen, edge = market.chains[alert.symbol], state.derived, alert.cond.extra[0]
    same = seen.__class__ is chain.Seen and seen.same(market.today, now)
    if not same:
        seen = chain.seen_of(market.today, now)
    past = _past(alert, state, seen, now, same)
    if past != seen.past:
        seen = seen._replace(past=past)
    return Edges(now.pcr, edge, edge, seen, price=now.spot, anew=not same,
                 figure=(len(now.used), now.of, now.expiry))  # fmt: skip


def settle(alert, fire):
    return fire


def _past(alert, state, seen: chain.Seen, now: chain.Reading, same: bool) -> int | None:
    """The time of the first reading of these strikes, if the ratio stood past the level then and has not
    come back since. One judged at candle close is seeded by its first candle's close, and comes back at
    a close too."""
    way, edge = alert.cond.direction, alert.cond.extra[0]
    if way == EITHER:  # a crossing is told whichever side it stands on
        return None
    beyond = now.pcr >= edge if way == UP else now.pcr <= edge
    seeding = not same or alert.frequency == AT_CLOSE and _first_candle(state)
    if seeding:
        return (seen.past or now.at) if beyond else None
    if alert.frequency == AT_CLOSE:
        beyond = state.side is None or state.side * way >= 0
    return seen.past if beyond else None


def _first_candle(state) -> bool:
    return state.forming is not None and state.forming.anew and not state.forming.judged


def standing(alert, state) -> str | None:
    """The card's words while the ratio stands past a level it had passed at its first reading."""
    seen = state.derived
    if seen.__class__ is not chain.Seen or seen.past is None:
        return None
    way = "Above" if alert.cond.direction == UP else "Below"
    return (f"{way} {alert.params['level']} since these strikes were first read at {hm(seen.past)}: that "
            "is not told. It alerts when it comes back and crosses again")  # fmt: skip


# ---- the words ---------------------------------------------------------------------------------


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('NIFTY put-call ratio crossed above 1.20', 'now 1.21, NIFTY at 26,012.35 · of the 21 strikes
    nearest the money, expiry 29 Dec')."""
    used, of, expiry = fire.figure
    way = "above" if fire.direction == UP else "below"
    level, value = chain.ratio(fire.level), chain.ratio(fire.value, fire.level)
    strikes = f"{chain.of_strikes(used, of)}, {chain.expiry(expiry)}"
    if alert.frequency == AT_CLOSE:
        span = f" ({hm(fire.span[0])} to {hm(fire.span[1])})" if fire.span is not None else ""
        lead = close_lead(alert, name)
        return f"{lead} with the put-call ratio {way} {level}", f"close {value}{span} · {strikes}"
    index = f", {name} at {amount(alert, fire.price)}" if fire.price is not None else ""
    return f"{name} put-call ratio crossed {way} {level}", f"now {value}{index} · {strikes}"


def amounts(alert, fire) -> tuple[str, str]:
    return chain.ratio(fire.value, fire.level), chain.ratio(fire.level)


def condition(alert) -> str:
    """'Put-call ratio of the 21 strikes nearest the money crosses above 1.20'."""
    params = alert.params
    way = {"above": " above", "below": " below"}.get(params["direction"], "")
    strikes = chain.of_strikes(chain.STRIKES, chain.STRIKES)
    return f"Put-call ratio {strikes} crosses{way} {params['level']}"


def today_words(alert, past, market, today: date) -> str | None:
    """'Now 1.12 at 10:42, strikes 25,500 to 26,500, expiry 29 Dec'."""
    now = market.chains.get(alert.symbol)
    if now.__class__ is not chain.Reading:
        return None
    return f"Put-call ratio {chain.ratio(now.pcr)} {chain.where(now)}"
