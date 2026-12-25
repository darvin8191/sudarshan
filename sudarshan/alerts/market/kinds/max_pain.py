"""An index's max pain moves to another strike and stays there (M10.2, D9, kind ``max_pain``). Pure.

**What is judged:** max pain of the 21 strikes nearest the money of the index's nearest expiry: the strike
at which the writers of those options would pay out least (chain.py says which options, and when they
count). **When:** once a second inside the index's session.

It is told once max pain has stood at another strike for 3 minutes without a break, counted from the
strike it stood at before for as long. So a flicker to the next strike and back is never told, nor a
walk that has not settled. The day's first strike, and the first after the strikes followed changed, only
say where it stands. A stretch in which it was not checked (more than 10 seconds) starts the 3
minutes again: nobody saw whether it stayed.

**Not judged**, and the card says which: as the put-call ratio's (pcr.py).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from sudarshan.alerts.market import chain
from sudarshan.alerts.market.clock import GAP_MS
from sudarshan.alerts.market.grain import Grain
from sudarshan.alerts.market.kindbase import (
    EITHER,
    EVERY_TIME,
    LEVEL,
    NEVER,
    Compiled,
    Edges,
    Kind,
)
from sudarshan.alerts.market.wording import amount, hm

NAME = "max_pain"
LAST_VALUES = False
UNREAD, NOTES = chain.UNREAD, chain.NOTES
unread = chain.unread
#: Max pain has moved once it has stood at another strike for this long.
STAY_MS = 3 * 60_000


def check(params, segment: str, grain: Grain, day: date | None = None) -> dict[str, Any]:
    return {}


def compile_(params: Mapping[str, Any], grain: Grain, segment: str) -> Compiled:
    return Compiled(LEVEL, EITHER, chain.SOURCE)


KIND = Kind(
    check,
    compile_,
    lambda p: "Max pain",
    EVERY_TIME,
    wait_s=60,
    no_close="Max pain is told once it has stood at another strike for 3 minutes, so 'At candle "
    "close' is not available for it. Pick another frequency.",
    refuses=chain.refuses,
)


def needs(alert) -> tuple[int, int] | None:
    return None


def edges(alert, state, frame, value: int, at: int, market, past):
    """The strike max pain is known to stand at, against the one it stood at before."""
    why = chain.unread(alert, market)
    if why is not None:
        return why
    now, seen = market.chains[alert.symbol], state.derived
    if seen.__class__ is not chain.Seen or not seen.same(market.today, now):
        seen = chain.seen_of(market.today, now)
    known, seen, since = seen.pain, *stay(seen, now.pain, at)
    if known is None or seen.pain == known:  # nothing to tell: it stands where it stood
        return Edges(now.pain, NEVER, -NEVER, seen, price=now.spot)
    return Edges(seen.pain, known + 1, known - 1, seen, price=now.spot,
                 figure=(known, since, len(now.used), now.of, now.expiry))  # fmt: skip


def stay(seen: chain.Seen, strike: int, at: int) -> tuple[chain.Seen, int | None]:
    """(what is known once max pain is seen at ``strike``, since when it has stood there)."""
    if strike == seen.pain:
        return seen._replace(other=None, since=None, at=at), None
    broken = seen.at is None or at - seen.at > GAP_MS
    if strike != seen.other or broken:
        return seen._replace(other=strike, since=at, at=at), at
    if at - seen.since < STAY_MS:
        return seen._replace(at=at), seen.since
    return seen._replace(pain=strike, other=None, since=None, at=at), seen.since


def settle(alert, fire):
    """The level a fire is told and logged with is the strike it moved from."""
    return fire._replace(level=fire.figure[0])


# ---- the words ---------------------------------------------------------------------------------


def describe(alert, fire, name: str, today: date) -> tuple[str, str]:
    """('NIFTY max pain moved from 26,000 to 26,100', 'it has stood there since 10:42, NIFTY at
    26,088.10 · of the 21 strikes nearest the money, expiry 29 Dec')."""
    was, since, used, of, expiry = fire.figure
    title = f"{name} max pain moved from {chain.strike(was)} to {chain.strike(fire.value)}"
    return title, (
        f"it has stood there since {hm(since)}, {name} at {amount(alert, fire.price)} · "
        f"{chain.of_strikes(used, of)}, {chain.expiry(expiry)}"
    )


def amounts(alert, fire) -> tuple[str, str]:
    return chain.strike(fire.value), chain.strike(fire.level)


def condition(alert) -> str:
    strikes = chain.of_strikes(chain.STRIKES, chain.STRIKES)
    return f"Max pain {strikes} moves to another strike and stays there for 3 minutes"


def today_words(alert, past, market, today: date) -> str | None:
    """'Max pain 26,000 at 10:42, strikes 25,500 to 26,500, expiry 29 Dec'."""
    now = market.chains.get(alert.symbol)
    if now.__class__ is not chain.Reading:
        return None
    return f"Max pain {chain.strike(now.pain)} {chain.where(now)}"
