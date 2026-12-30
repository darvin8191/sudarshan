"""An index's own IV now by the screener's own rules (M10.2, D9). Pure.

Which expiry is ``screener.record``'s (the record ranks on it), what the IV is ``screener.options``'
(``atm_iv``: the mean of the call's and the put's), and its unit ``record.hundredths``', never a second
copy. Loaded only once an alert needs it (ivs.py), as strikes.py is.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from typing import Any, NamedTuple

from sudarshan.alerts.market.ownyear import EACH_SIDE, EMPTY, FIRST, LATE, Own, Reading
from sudarshan.alerts.market.sessions import day_key
from sudarshan.screener import chains, options, record, universe
from sudarshan.screener.types import Why


class Window(NamedTuple):
    """The strikes nearest the money followed for one index's IV."""

    symbol: str
    expiry: int
    #: Their rows in the master contract (universe.Listing).
    legs: tuple[Any, ...]
    #: Every strike of that expiry, and the window's outermost two, in paise.
    levels: tuple[int, ...]
    low: int
    high: int


def month_end(
    rows: Iterable[Mapping], symbol: str, today: date, sessions_to: Callable[[date], int]
) -> tuple[Any, ...]:
    """The calls and puts of the expiry the record ranks ``today`` on, of an underlying's rows."""
    found = [universe.listing_of(row) for row in rows]
    mine = [r for r in found if r.underlying == symbol and r.kind in ("CE", "PE")
            and r.strike and r.expiry and r.expiry >= today]  # fmt: skip
    expiry = record.monthly((r.expiry for r in mine), today, sessions_to)
    return tuple(r for r in mine if r.expiry == expiry)


def _nearest(levels: Sequence[int], spot: int) -> int:
    """The place of the ATM strike; the lower of two as near, as options.atm takes."""
    return min(range(len(levels)), key=lambda i: (abs(levels[i] - spot), i))


def place(rows: Sequence[Any], symbol: str, spot: int) -> Window:
    """The ATM strike and EACH_SIDE on either side of it."""
    levels = tuple(sorted({row.strike for row in rows}))
    at = _nearest(levels, spot)
    kept = levels[max(0, at - EACH_SIDE) : at + EACH_SIDE + 1]
    legs = tuple(row for row in rows if kept[0] <= row.strike <= kept[-1])
    return Window(symbol, day_key(rows[0].expiry), legs, levels, kept[0], kept[-1])


def outgrown(window: Window, spot: int) -> bool:
    """Whether the money has reached the window's outermost strike, and there is one beyond it."""
    at = window.levels[_nearest(window.levels, spot)]
    return (at <= window.low and window.low != window.levels[0]) or (
        at >= window.high and window.high != window.levels[-1]
    )


def read(
    window: Window, frames: Mapping[str, Mapping], spot: int, now: int, since: int, year: Own
) -> Reading | str:
    """The index's own IV at ``now``, or what it waits for. ``since``: when the price feed last paused;
    an option counts only once it has sent a frame after it."""
    levels = sorted({leg.strike for leg in window.legs})
    strike = levels[_nearest(levels, spot)]
    given: dict[str, float | None] = {}
    for leg in window.legs:
        if leg.strike != strike:
            continue
        frame = frames.get(leg.key) or {}
        heard = frame.get("ts_recv")
        if heard.__class__ is not int or heard <= since:
            return FIRST
        if not chains.fresh(frame, max(now, heard)):
            return LATE
        value = frame.get("iv")
        given[leg.kind] = value if value.__class__ in (int, float) and value > 0 else None
    row = options.Strike(strike, ce_iv=given.get("CE"), pe_iv=given.get("PE"))
    found = options.atm_iv(options.Chain(window.symbol, spot, (row,)))
    iv = None if isinstance(found, Why) else record.hundredths(found)
    return EMPTY if iv is None else Reading(now, window.expiry, strike, iv, spot, year)
