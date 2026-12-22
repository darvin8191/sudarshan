"""Rollover (M9.9): how much of an underlying's open interest is already in next month's future. Pure.

    next month's open interest / (this month's + next month's) x 100

Both are read at the run's candle close, from the day's sealed minutes: what a contract's last trade
by then left it at. Next month's future may not have traded yet today; its open interest is then what
the feed's own frame of today says, or, when its first trade came after the moment asked (a late
run), what yesterday's closing record holds. A pause between a contract's last trade and the moment
means nobody saw it: "Not checked", as every open interest reading.

It means something only while positions move: it is counted in the last ``catalog.ROLL_SESSIONS``
sessions before the nearest future's expiry and on that day, and says how far away the expiry is
until then. The nearest future is the one that expires today on the expiry day itself.

``of_universe`` picks the two futures of each row of a screen's universe from the master, for the
``roll`` universe a rollover line makes the screener follow (chains.needs); ``followed`` reads them
back from what is followed, by underlying. The third month is not counted: it holds little, and the
figure answers "already in next month's".
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from fractions import Fraction
from typing import Any

from sudarshan.alerts.market.clock import Market

from . import catalog as cat
from . import events, moments
from .bars import Bars
from .types import NO_CANDLE, NO_DATA, OVER_LIMIT, ROLLOVER, Why

#: The kind of the universe a rollover line needs followed: its ``id`` names the screen's own.
ROLL = "roll"
#: Each underlying's followed futures as (expiry YYYYMMDD, key), the nearest first.
Months = Mapping[str, Sequence[tuple[int, str]]]


def of_universe(underlyings: Iterable[str], futures: Iterable[Any], today: date) -> list[Any]:
    """The two nearest futures not yet past of each underlying (listings with ``underlying`` and
    ``expiry``), by underlying and expiry; one that has a single month listed gives that one."""
    wanted = set(underlyings)
    months: dict[str, list[Any]] = {}
    for row in futures:
        if row.underlying in wanted and row.expiry is not None and row.expiry >= today:
            months.setdefault(row.underlying, []).append(row)
    return [
        row
        for _, rows in sorted(months.items())
        for row in sorted(rows, key=lambda r: r.expiry)[:2]
    ]


def followed(
    universes: Mapping[str, Iterable[Any]], underlying_of: Callable[[str, str], str]
) -> Months:
    """Each underlying's futures among the ``roll`` universes followed (members with ``symbol``,
    ``segment`` and ``key``), the nearest expiry first."""
    out: dict[str, dict[str, int]] = {}
    for name, members in universes.items():
        if name.partition(":")[0] != ROLL:
            continue
        for member in members:
            expiry = events.contract_expiry(member.symbol, member.segment)
            if expiry is not None:
                name_of = underlying_of(member.symbol, member.segment)
                out.setdefault(name_of, {})[member.key] = expiry
    return {
        name: sorted((expiry, key) for key, expiry in keys.items()) for name, keys in out.items()
    }


def _oi(
    key: str,
    at: int,
    bars: Bars,
    market: Market,
    frame: Mapping[str, Any] | None,
    before: int | None,
) -> int | Why:
    found = moments.at(bars, key, at, market)
    if isinstance(found, moments.Moment):
        return found.oi if found.oi > 0 else Why(NO_DATA, ("oi",))
    if found.code != NO_CANDLE:
        return found
    if bars.first(key) is not None:  # its first trade came after the moment: as it closed yesterday
        return before if before else Why(NO_DATA, ("oi",))
    oi = (frame or {}).get("oi")
    return int(oi) if oi else Why(NO_DATA, ("oi",))  # 0 is "not sent" on the feed


def answer(
    months: Sequence[tuple[int, str]],
    at: int,
    *,
    bars: Bars,
    market: Market,
    frames: Mapping[str, Mapping[str, Any]],
    prev_oi: Mapping[str, int],
    days: Sequence[int],
    over: frozenset[str] = frozenset(),
    limit: int = 0,
) -> Fraction | Why:
    """The rollover of one underlying at the minute's close ``at``, in percent, or why there is none.
    ``months`` are its followed futures (``followed``), ``days`` the exchange's sessions from the
    run's on, ``over`` the keys the limit of ``limit`` instruments left out."""
    if len(months) < 2:
        return Why(ROLLOVER, ("months", 0))
    away = events.expiry_days(months[0][0], days)
    if isinstance(away, Why):
        return away
    if away > cat.ROLL_SESSIONS:
        return Why(ROLLOVER, ("far", away))
    pair = [key for _, key in months[:2]]
    if over.intersection(pair):
        return Why(OVER_LIMIT, (limit,))
    read = [_oi(key, at, bars, market, frames.get(key), prev_oi.get(key)) for key in pair]
    for found in read:
        if isinstance(found, Why):
            return found
    near, following = read
    return Fraction(100 * following, near + following)


__all__ = ["ROLL", "answer", "followed", "of_universe"]
