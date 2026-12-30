"""MCX and currency (M10.2): their sessions, contract by contract. Pure.

    MCX_FO          metals and energy, and indices of them   09:00-23:30, and to 23:55 while New
                                                             York is on winter time
                    farm contracts tied to a world price     09:00-21:00
                    other farm contracts                     09:00-17:00
    NCD_FO, BCD_FO  a currency against the rupee             09:00-17:00
                    one foreign currency against another     09:00-19:30

There is no pre-open, no closing auction and no closing value on them: the last trade is the day's
last. They keep calendars of their own: on some of NSE's holidays MCX opens for the evening alone,
from 17:00, and on some of its own days it opens for the morning alone. Which day has which hours is
not known here: the exchange's own span of a day is an argument (``own_hours``), as Upstox's calendar
gives it (sudarshan/feed/markets.py, the one the price feed and the alerts both read).

These segments are not in ``sessions.SEGMENTS``, the table of NSE's and BSE's segments that the
screener, the journal and the portfolio read too: nothing of theirs moves with MCX's evening.

A contract with hours of its own has a session key of its own, its **grid**: ``MCX_FO+farm`` beside
``MCX_FO`` (``grid_of``). It is what its alerts are judged on, as ``NSE_EQ+auction`` is for a stock.

The hours are the exchanges' as brokers publish them. MCX moves its close on the first trading day
after New York changes its clocks (its revisions of 3 Nov 2025, 9 Mar 2026 and 2 Nov 2026), which
``us_winter`` works out. A contract whose hours are in doubt is given the longer ones: an alert that
says it watches a market that has closed costs nothing, one that stops while its market moves is the
one thing an alert must never do.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from sudarshan.alerts.market.sessions import Session, day_key, epoch_ms

MCX = "MCX_FO"
CURRENCY = frozenset({"NCD_FO", "BCD_FO"})
#: The segments whose day is not NSE's.
SEGMENTS = CURRENCY | {MCX}
#: OpenAlgo's exchange for each.
EXCHANGES = {"MCX": MCX, "CDS": "NCD_FO", "BCD": "BCD_FO"}
#: The contracts of a segment that keep other hours than its main ones.
LINKED_FARM, FARM, CROSS = "linked_farm", "farm", "cross"
OPEN = 9 * 60
#: MCX's evening on a day it does not open in the morning.
EVENING = 17 * 60
SUMMER_CLOSE, WINTER_CLOSE = 23 * 60 + 30, 23 * 60 + 55
RUPEE_CLOSE = 17 * 60
OTHER_CLOSE = {(MCX, LINKED_FARM): 21 * 60, (MCX, FARM): 17 * 60} | {
    (segment, CROSS): 19 * 60 + 30 for segment in CURRENCY}  # fmt: skip
#: Which contracts those are, by the name before the expiry date in OpenAlgo's symbol.
GROUPS: dict[str, tuple[str, ...]] = {
    FARM: ("MENTHAOIL", "CARDAMOM"),
    LINKED_FARM: ("COTTON", "COTTONCNDY", "COTTONOIL", "CPO", "KAPAS"),
    CROSS: ("EURUSD", "GBPUSD", "USDJPY"),
}
_GROUP_OF = {name: group for group, names in GROUPS.items() for name in names}
_NAME = re.compile(
    r"(?P<name>.+?)\d{2}(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\d{2}(?:FUT|\d.*)"
)
Span = tuple[int, int]  # IST minutes after midnight, [start, end)

_CHART = "Until then, an alert set on the chart in Trading works while that chart is open."
REFUSAL = {
    MCX: "MCX trades to 23:30, and to 23:55 from November to March, but the price feed closes at "
    f"15:55: an alert would go quiet while its market still moves. So none is set on MCX yet. {_CHART}",
    "currency": "Currency contracts trade to 17:00, but the price feed closes at 15:55, and their "
    "prices move in steps finer than a paisa, which alerts do not count in. So none is set on them "
    f"yet. {_CHART}",
    "other": "Market alerts work on NSE, BSE, NFO and BFO instruments and their indices for now.",
}


def refusal(exchange: object) -> str:
    """Why no market alert is set on ``exchange``, for the owner: the cause and what works now."""
    segment = EXCHANGES.get(exchange) if isinstance(exchange, str) else None
    if segment is None:
        return REFUSAL["other"]
    return REFUSAL[MCX if segment == MCX else "currency"]


def us_winter(day: date) -> bool:
    """New York on winter time: from the first Sunday of November to the second of March."""
    return not _sunday(day.year, 3, 2) <= day < _sunday(day.year, 11, 1)


def _sunday(year: int, month: int, nth: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (nth - 1))


def grid_of(segment: str, symbol: str) -> str:
    """The session key of a contract: its segment, or ``MCX_FO+farm`` for one with hours of its own.
    Any other segment is its own."""
    if segment not in SEGMENTS:
        return segment
    match = _NAME.fullmatch(symbol.upper())
    group = _GROUP_OF.get(match["name"] if match else "")
    return segment if group is None or (segment, group) not in OTHER_CLOSE else f"{segment}+{group}"


def hours(segment: str, day: date, group: str | None = None) -> Span | None:
    """A session in IST minutes on a day the segment trades; None for any other segment. ``group``
    names contracts with hours of their own (LINKED_FARM, FARM, CROSS)."""
    if segment not in SEGMENTS:
        return None
    if group is not None:
        close = OTHER_CLOSE.get((segment, group))
        return None if close is None else (OPEN, close)
    if segment in CURRENCY:
        return OPEN, RUPEE_CLOSE
    return OPEN, WINTER_CLOSE if us_winter(day) else SUMMER_CLOSE


def own_hours(grid: str, day: date, span: Span | None = None) -> Span | None:
    """The session of a contract's ``grid`` on ``day``. ``span`` is what its exchange trades that day
    (an evening alone, a morning alone, None: its usual hours); a contract that closes at another
    time than the exchange's main ones closes then, but never after an exchange that shut early.
    None when nothing of its session falls into that span."""
    segment, _, group = grid.partition("+")
    usual = hours(segment, day, group or None)
    if span is None or usual is None:
        return usual
    start, end = span
    if group:
        main = hours(segment, day)
        end = usual[1] if main is not None and end >= min(usual[1], main[1]) else end
    return (start, end) if start < end else None


def longest(segment: str, day: date, span: Span | None = None) -> Span | None:
    """The longest session of the segment's contracts on ``day``: how long its prices may move. A
    cross-currency contract trades on after the rupee's."""
    grids = [segment, *(f"{segment}+{group}" for of, group in OTHER_CLOSE if of == segment)]
    found = [own for grid in grids if (own := own_hours(grid, day, span)) is not None]
    return (min(s for s, _ in found), max(e for _, e in found)) if found else None


def session_on(grid: str, day: date, span: Span | None = None) -> Session | None:
    """``own_hours`` as the engine reads a session (sessions.Session), its key the grid's."""
    own = own_hours(grid, day, span)
    if own is None:
        return None
    return Session(grid, day_key(day), epoch_ms(day, own[0]), epoch_ms(day, own[1]))


def session(
    segment: str, day: date, *, trading_day: bool, group: str | None = None,
    evening_only: bool = False,
) -> Session | None:  # fmt: skip
    """The segment's session on ``day`` as the engine reads one (sessions.Session), or None when
    it does not trade: its own calendar says so, not NSE's. ``evening_only``: MCX opens at 17:00."""
    main = hours(segment, day) if trading_day else None
    if main is None or (group is not None and (segment, group) not in OTHER_CLOSE):
        return None
    span = own_hours(f"{segment}+{group}" if group else segment, day,
                     (EVENING, main[1]) if evening_only else None)  # fmt: skip
    if span is None:
        return None
    return Session(segment, day_key(day), epoch_ms(day, span[0]), epoch_ms(day, span[1]))
