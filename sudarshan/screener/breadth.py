"""F&O breadth (M9.9): how many of the F&O stocks are above their VWAP, above yesterday's close, in a
long build-up or in a short build-up, at a minute's close. Pure.

One reading serves a screen's line (the share in percent, the same for every row of the run), the
Screener page's small line and, later, a dashboard card (``payload``).

- The first two look at the shares themselves: the last sealed minute's price against the day's
  VWAP and against the previous close the feed carries.
- The build-ups look at each stock's nearest future: its price against its previous close, its
  open interest against yesterday's closing record, by the build-up board's own rule and minimums
  (``options.buildup``, 0.1% and 1%), so the two screens never count differently.
- A stock counts only with a trade in the last ``CURRENT_MS`` and no pause after it. Under
  ``ENOUGH`` of them with such a price there is no breadth, only the reason: a share of whatever
  happened to tick is not the market's.

Nothing here is followed for the page's sake: a figure exists while a screen follows the stocks or
the futures it is made of (chains.needs), inside the key limit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from sudarshan.alerts.market.clock import Market
from sudarshan.alerts.market.grain import paise

from . import catalog as cat
from . import moments, options
from .bars import CLOSE_CHECK_MS, MINUTE_MS, Bars
from .types import BREADTH_SHORT, NO_DATA, Why

#: A stock's price is current when its last trade is in a minute that ended this long ago at most.
CURRENT_MS = 5 * MINUTE_MS
#: The least share of the stocks that must have a current price.
ENOUGH = Fraction(9, 10)
STOCKS = tuple(what for what, spec in cat.BREADTH.items() if spec.universe == "fno_stocks")
FUTURES = tuple(what for what, spec in cat.BREADTH.items() if spec.universe == "fno_futures")


@dataclass(frozen=True, slots=True)
class Count:
    #: How many are, of how many that could be judged, of the F&O stocks looked at.
    n: int
    of: int
    total: int

    @property
    def share(self) -> Fraction:
        """In percent of those that could be judged."""
        return Fraction(100 * self.n, self.of)


Figure = Count | Why


@dataclass(frozen=True, slots=True)
class Breadth:
    #: The minute's close it was read at (epoch ms).
    at: int
    #: By the catalogue's names; a figure whose instruments nobody follows is not here.
    figures: Mapping[str, Figure] = field(default_factory=dict)

    def share(self, what: str) -> Fraction | Why:
        """The share a screen compares, in percent."""
        found = self.figures.get(what, Why(BREADTH_SHORT, (0, 0)))
        return found if isinstance(found, Why) else found.share

    @property
    def counted(self) -> bool:
        return any(isinstance(found, Count) for found in self.figures.values())


def moment_of(session: Any, now: int) -> int | None:
    """The latest minute's close of the cash session that is sealed at ``now``: what the breadth is
    read at for the page; None before the first one, or on a day without a session."""
    if session is None:
        return None
    close = now - CLOSE_CHECK_MS
    at = min(close - (close - session.start) % MINUTE_MS, session.end)
    return at if at > session.start else None


def _current(bars: Bars, key: str, at: int, market: Market) -> moments.Moment | None:
    now = moments.at(bars, key, at, market)
    if isinstance(now, Why) or at - (now.start + MINUTE_MS) > CURRENT_MS:
        return None
    return now


def _figure(n: int, of: int, total: int) -> Figure:
    return Count(n, of, total) if of and of >= ENOUGH * total else Why(BREADTH_SHORT, (of, total))


def _close(frames: Mapping[str, Mapping[str, Any]], key: str) -> int | None:
    return paise((frames.get(key) or {}).get("cp")) or None


def _stocks(bars, market, frames, at: int, members: list[Any]) -> dict[str, Figure]:
    above = dict.fromkeys(STOCKS, 0)
    judged = dict.fromkeys(STOCKS, 0)
    for member in members:
        now = _current(bars, member.key, at, market)
        if now is None:
            continue
        for what, against in (
            ("above_vwap", now.vwap),
            ("above_close", _close(frames, member.key)),
        ):
            if against:
                judged[what] += 1
                above[what] += now.price > against
    return {what: _figure(above[what], judged[what], len(members)) for what in STOCKS}


def _futures(bars, market, frames, at: int, members: list[Any], prev_oi) -> dict[str, Figure]:
    if members and not any(member.key in prev_oi for member in members):
        return dict.fromkeys(FUTURES, Why(NO_DATA, ("prev_oi",)))
    found = dict.fromkeys(cat.BUILDUP_STATES, 0)
    judged = 0
    for member in members:
        now = _current(bars, member.key, at, market)
        close, before = _close(frames, member.key), prev_oi.get(member.key)
        if now is None or close is None or before is None or now.oi < 0:
            continue
        judged += 1
        found[
            options.buildup(now.price, close, now.oi, before, cat.BOARD_MIN_PRICE, cat.BOARD_MIN_OI)
        ] += 1
    return {what: _figure(found[what], judged, len(members)) for what in FUTURES}


def read(
    bars: Bars,
    market: Market,
    frames: Mapping[str, Mapping[str, Any]],
    at: int,
    *,
    stocks: Iterable[Any] | None,
    futures: Iterable[Any] | None,
    prev_oi: Mapping[str, int],
) -> Breadth:
    """The breadth at the minute's close ``at``: ``stocks`` are the F&O stocks' shares and
    ``futures`` their nearest futures (members with a ``key``), None for a set nobody follows;
    ``prev_oi`` is each future's open interest at yesterday's close. A moment after the cash close
    (a check of a futures screen at 15:45, or after the close) reads the market at that close."""
    cash = market.sessions.get("NSE_EQ")
    at = min(at, cash.end) if cash is not None else at
    figures: dict[str, Figure] = {}
    if stocks is not None:
        figures |= _stocks(bars, market, frames, at, list(stocks))
    if futures is not None:
        figures |= _futures(bars, market, frames, at, list(futures), prev_oi)
    return Breadth(at, figures)


__all__ = [
    "CURRENT_MS",
    "ENOUGH",
    "FUTURES",
    "STOCKS",
    "Breadth",
    "Count",
    "Figure",
    "moment_of",
    "read",
]
