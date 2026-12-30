"""NIFTY's or BANKNIFTY's own IV crosses a place in its last year (M10.2, D9, kind ``iv_rank``). Pure.

    rank         where the index's IV sits between the year's lowest and highest, 0 to 100
    percentile   the share of the year's sessions on which it was lower, in percent

**Which IV and which year:** ownyear.py and ivs.py. The figures are India VIX's own functions
(kinds/vix_rank.py), on hundredths of a per cent, and the Options page's for the same days
(options/ivYear.ts, vectors/iv_rank.json).

**What is judged:** once a second inside the index's session, or, at candle close, the last reading of
the candle, as a put-call ratio is. A crossing is a move from one side of the level to it or past it,
between two readings of the same session, the same month-end and the same year. The day's first reading,
and the first after one of these changed, only says on which side it stands: an IV already past the level
there is not told, and the card says so for as long as it stands past it (``standing``). The ATM strike
moving with the index is no such change: the IV of the money is one figure, as it is from day to day in
the record.

**Not judged**, and the card says which: until the year is read, and with fewer than 60 sessions in it (an
alert cannot be set then: desk.py); while the call or the put at the money sent nothing for 2 minutes, or
not since the price feed paused; when the IV was the same every day (no rank).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from sudarshan.alerts.market import chain, ownyear
from sudarshan.alerts.market.grain import Grain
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
)
from sudarshan.alerts.market.kinds import vix_rank
from sudarshan.alerts.market.wording import amount, close_lead, hm

NAME = "iv_rank"
#: Its readings are not trades: an index's closing value is no part of them.
LAST_VALUES = False
UNREAD, NOTES = ownyear.UNREAD, ownyear.NOTES

NOT_KEPT = (
    "IV rank is kept for NIFTY and BANKNIFTY, and for India VIX (INDIAVIX). Pick one of them."
)
_UNITS = {vix_rank.RANK: "IV rank", vix_rank.PERCENTILE: "IV percentile"}


def refuses(symbol: str, segment: str) -> str | None:
    kept = symbol.strip().upper() in ownyear.UNDERLYINGS and segment == ownyear.SEGMENT
    return None if kept else NOT_KEPT


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    extra = (params["what"], params["level"])
    return Compiled(CROSS, DIRECTIONS[params["direction"]], chain.SOURCE, extra=extra)


KIND = Kind(vix_rank.check, compile_, lambda p: _UNITS[p["what"]], ONCE, refuses=refuses)


def needs(alert) -> tuple[int, int] | None:
    return None


def unread(alert, market):
    """Why its IV or its year is not there now; None when they are."""
    found = market.ivs.get(alert.symbol, UNREAD)
    return None if found.__class__ is ownyear.Reading else found


def _same(seen, market, now: ownyear.Reading) -> bool:
    """Whether the last reading was of this session, month-end and year (its low, high and days)."""
    return seen.__class__ is chain.Seen and seen[:5] == _seen(market.today, now)[:5]


def _seen(session: int, now: ownyear.Reading) -> chain.Seen:
    """What market.db keeps of a reading (chain.Seen): the session, the month-end and the year."""
    year = now.year
    return chain.Seen(session, now.expiry, year.low, year.high, (len(year.closes), year.worked_out))


def edges(alert, state, frame, value: int, at: int, market, past):
    """The IV now against the level its year puts there."""
    why = unread(alert, market)
    if why is not None:
        return why
    now, seen = market.ivs[alert.symbol], state.derived
    what, wanted = alert.cond.extra
    level = vix_rank.level_of(what, now.year, wanted)
    if level is None:
        return ownyear.FLAT
    up, down = level
    same = _same(seen, market, now)
    if not same:
        seen = _seen(market.today, now)
    past = _past(alert, state, seen, now, up, down, same)
    if past != seen.past:
        seen = seen._replace(past=past)
    year = now.year
    figure = (vix_rank.place(what, year, now.iv), len(year.closes), year.low, year.high,
              year.worked_out, now.expiry)  # fmt: skip
    return Edges(now.iv, up, down, seen, price=now.spot, anew=not same, figure=figure)


def settle(alert, fire):
    return fire


def _past(alert, state, seen: chain.Seen, now: ownyear.Reading, up: int, down: int, same: bool):
    """The time of the first reading, if the IV stood past the level then and has not come back since
    (kinds/pcr.py)."""
    way = alert.cond.direction
    if way == EITHER:  # a crossing is told whichever side it stands on
        return None
    beyond = now.iv >= up if way == UP else now.iv <= down
    forming = state.forming
    first_candle = forming is not None and forming.anew and not forming.judged
    if not same or (alert.frequency == AT_CLOSE and first_candle):
        return (seen.past or now.at) if beyond else None
    if alert.frequency == AT_CLOSE:
        beyond = state.side is None or state.side * way >= 0
    return seen.past if beyond else None


def standing(alert, state) -> str | None:
    """The card's words while the IV stands past a place it had passed at its first reading."""
    seen = state.derived
    if seen.__class__ is not chain.Seen or seen.past is None:
        return None
    what, level = alert.cond.extra
    way = "Above" if alert.cond.direction == UP else "Below"
    return (f"{way} {what} {level} since it was first read at {hm(seen.past)}: that is not told. It alerts "
            "when it comes back and crosses again")  # fmt: skip


# ---- the words ---------------------------------------------------------------------------------


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('NIFTY IV rank crossed above 80', 'now 82: IV 17.62%, NIFTY at 26,012.35 · of its last 126
    sessions (9.80% to 19.20%), 120 worked out from closing prices · 29 Dec expiry')."""
    what, level = alert.cond.extra
    place, *year, expiry = fire.figure
    unit, way = _UNITS[what], "above" if fire.direction == UP else "below"
    of = f"{ownyear.of_year(tuple(year))} · {ownyear.expiry(expiry)}"
    iv = f"IV {ownyear.percent(fire.value)}"
    if alert.frequency == AT_CLOSE:
        span = f" ({hm(fire.span[0])} to {hm(fire.span[1])})" if fire.span is not None else ""
        return (
            f"{close_lead(alert, name)} with its {unit} {way} {level}",
            f"{place}: {iv}{span} · {of}",
        )
    index = f", {name} at {amount(alert, fire.price)}" if fire.price is not None else ""
    return f"{name} {unit} crossed {way} {level}", f"now {place}: {iv}{index} · {of}"


def amounts(alert, fire) -> tuple[str, str]:
    return str(fire.figure[0]), str(alert.cond.extra[1])


def condition(alert) -> str:
    """'IV rank in its last year crosses above 80'."""
    what, level = alert.cond.extra
    way = {"above": " above", "below": " below"}.get(alert.params["direction"], "")
    return f"{_UNITS[what]} in its last year crosses{way} {level}"


def today_words(alert, past, market, today: date) -> str | None:
    """'IV rank 43 at 10:42: 13.42% · rank 80 today is 17.36% or more · of its last 126 sessions (9.80%
    to 19.20%), 120 worked out from closing prices'."""
    now = market.ivs.get(alert.symbol)
    if now.__class__ is not ownyear.Reading:
        return None
    what, level = alert.cond.extra
    found = vix_rank.level_of(what, now.year, level)
    if found is None:
        return None
    up, down = (ownyear.percent(edge) for edge in found)
    where = {"above": f"{up} or more", "below": f"{down} or less"}.get(
        alert.params["direction"], f"{up} to {down}")  # fmt: skip
    year = now.year
    of = ownyear.of_year((len(year.closes), year.low, year.high, year.worked_out))
    place = vix_rank.place(what, year, now.iv)
    return (f"{_UNITS[what]} {place} at {hm(now.at)}: {ownyear.percent(now.iv)} · {what} {level} today is "
            f"{where} · {of}")  # fmt: skip
