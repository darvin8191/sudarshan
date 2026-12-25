"""An option window and its figures by the screener's own rules (M10.2, D9). Pure.

The window, its placing again and the figures are ``screener.universe``'s, ``screener.chains``' and
``screener.options``', never a second copy: a screen and an alert that read the same strikes at the same
moment say the same. What is the alert's own is in chain.py: every option must have a figure that counts.

Loaded only once an alert needs it (chains.py): the screener's modules take memory this service would
otherwise not use.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from types import MappingProxyType
from typing import Any, NamedTuple

from sudarshan.alerts.market.chain import (
    EACH_SIDE,
    EMPTY,
    FIRST,
    LATE,
    MOST_EMPTY,
    QUIET_MS,
    SCALE,
    Reading,
    Seen,
)
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.sessions import day_key
from sudarshan.screener import chains, options, universe
from sudarshan.screener.types import Why


class Window(NamedTuple):
    """The options followed for one index."""

    symbol: str
    expiry: int
    #: Their rows in the master contract (universe.Listing).
    legs: tuple[Any, ...]
    #: Every strike of that expiry, and the window's outermost two, in paise.
    levels: tuple[int, ...]
    low: int
    high: int
    #: When it was placed, if another was followed before it today.
    moved_at: int | None = None

    @property
    def strikes(self) -> int:
        return len({leg.strike for leg in self.legs})


def nearest(rows: Iterable[Mapping], symbol: str, today: date) -> tuple[Any, ...]:
    """The calls and puts of the nearest expiry not yet past, of an underlying's rows of the master."""
    found = [universe.listing_of(row) for row in rows]
    mine = [r for r in found if r.underlying == symbol and r.kind in ("CE", "PE")
            and r.strike and r.expiry and r.expiry >= today]  # fmt: skip
    first = min((r.expiry for r in mine), default=None)
    return tuple(r for r in mine if r.expiry == first)


def place(
    rows: Sequence[Any], symbol: str, spot: int, today: date, kept: Seen | None = None
) -> Window | None:
    """The window around ``spot`` (paise); the one an alert's state kept, when that still holds. None:
    no option of this index is listed."""
    levels = tuple(universe.chain_levels(rows, symbol, today))
    if not levels:
        return None
    expiry = day_key(min(r.expiry for r in rows if r.expiry >= today))
    if kept is not None and kept.expiry == expiry and {kept.low, kept.high} <= set(levels):
        if not universe.near_edge(levels, kept.low, kept.high, spot, EACH_SIDE):
            legs = tuple(r for r in rows if kept.low <= r.strike <= kept.high)
            return Window(symbol, expiry, legs, levels, kept.low, kept.high)
    picked = {member.key for member in universe.option_window(rows, symbol, spot, today, EACH_SIDE)}
    legs = tuple(r for r in rows if r.key in picked)
    held = sorted({r.strike for r in legs})
    return Window(symbol, expiry, legs, levels, held[0], held[-1])


def outgrown(window: Window, spot: int) -> bool:
    """Whether the index has come so near a side of the window that it is placed again."""
    return universe.near_edge(window.levels, window.low, window.high, spot, EACH_SIDE)


def read(
    window: Window,
    frames: Mapping[str, Mapping],
    spot: int,
    now: int,
    since: int = 0,
    followed: Mapping[str, int] = MappingProxyType({}),
) -> Reading | Waiting:
    """The chain's figures at ``now``, or what they wait for. ``since``: when the price feed last
    paused; an option counts only once it has sent a frame after it. ``followed``: since when each
    option is followed: one heard after that may be quiet for longer (chain.QUIET_MS)."""
    legs, of = window.legs, len(window.legs)
    heard = {leg.key: _heard(frames.get(leg.key)) for leg in legs}
    # a frame can come after this second's work began: it is no old one
    moment = max([now, *(at for at in heard.values() if at is not None)])
    first = late = 0
    for key, at in heard.items():
        if at is None or at <= since:
            first += 1
        elif at >= followed.get(key, moment + 1):
            late += moment - at > QUIET_MS
        else:
            first += not chains.fresh(frames[key], moment)
    if first:
        return Waiting(FIRST, (first, of))
    if late:
        return Waiting(LATE, (late, of))
    # each figure stands as of now: the screener's own limit has no say here
    standing = {key: {**frames[key], "ts_recv": moment} for key in heard}
    made = chains.chain_of(window.symbol, legs, standing, spot, moment)
    strikes = made.strikes if made.__class__ is options.Chain else ()
    used = tuple(s.strike for s in strikes if s.ce_oi is not None and s.pe_oi is not None)
    empty = Waiting(EMPTY, (window.strikes - len(used), window.strikes))
    if empty.detail[0] > MOST_EMPTY or not used:
        return empty
    ratio, pain = options.pcr(made), options.max_pain(made)
    if ratio.__class__ is Why or pain.__class__ is Why:
        return empty
    return Reading(now, window.expiry, window.low, window.high, used, window.strikes,
                   int(ratio * SCALE), pain, spot, window.moved_at)  # fmt: skip


def _heard(frame: Mapping | None) -> int | None:
    at = None if frame is None else frame.get("ts_recv")
    return at if at.__class__ is int else None
