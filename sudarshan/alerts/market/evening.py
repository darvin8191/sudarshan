"""MCX and currency (M10.2): their sessions, and why no alert is set on them yet. Pure.

    MCX_FO          metals and energy, and indices of them   09:00-23:30, and to 23:55 while New
                                                             York is on winter time
                    farm contracts tied to a world price     09:00-21:00
                    other farm contracts                     09:00-17:00
    NCD_FO, BCD_FO  a currency against the rupee             09:00-17:00
                    one foreign currency against another     09:00-19:30

There is no pre-open, no closing auction and no closing value on them: the last trade is the day's
last. MCX has a calendar of its own: on some of NSE's holidays it opens for the evening alone, from
17:00 (``evening_only``).

``sessions.SEGMENTS`` does not hold these segments, so nothing is judged on them and spec.check
refuses an alert there with ``refusal``. What stops them is the feed: it holds its one Upstox socket
on NSE's trading days until 15:55 (sudarshan/feed/window.py), and from then an alert would be silent
while its market still moves, the one thing an alert must never be. Currency prices also move in
steps finer than a paisa (0.0025), the unit the engine counts in (grain.py). README.md, "MCX and
currency", lists what the feed needs first.

The hours are the exchanges' as brokers publish them. MCX moves its close on the first trading day
after New York changes its clocks (its revisions of 3 Nov 2025, 9 Mar 2026 and 2 Nov 2026), which
``us_winter`` works out. Which farm contracts are which is for the contract list to say, not here.
"""

from __future__ import annotations

from datetime import date, timedelta

from sudarshan.alerts.market.sessions import Session, day_key, epoch_ms

MCX = "MCX_FO"
CURRENCY = frozenset({"NCD_FO", "BCD_FO"})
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


def hours(segment: str, day: date, group: str | None = None) -> tuple[int, int] | None:
    """A session in IST minutes on a day the segment trades; None for any other segment. ``group``
    names contracts with hours of their own (LINKED_FARM, FARM, CROSS)."""
    if segment != MCX and segment not in CURRENCY:
        return None
    if group is not None:
        close = OTHER_CLOSE.get((segment, group))
        return None if close is None else (OPEN, close)
    if segment in CURRENCY:
        return OPEN, RUPEE_CLOSE
    return OPEN, WINTER_CLOSE if us_winter(day) else SUMMER_CLOSE


def session(
    segment: str, day: date, *, trading_day: bool, group: str | None = None,
    evening_only: bool = False,
) -> Session | None:  # fmt: skip
    """The segment's session on ``day`` as the engine reads one (sessions.Session), or None when
    it does not trade: its own calendar says so, not NSE's. ``evening_only``: MCX opens at 17:00."""
    span = hours(segment, day, group) if trading_day else None
    if span is None:
        return None
    start = EVENING if evening_only else span[0]
    if start >= span[1]:  # a farm contract on an evening-only day
        return None
    return Session(segment, day_key(day), epoch_ms(day, start), epoch_ms(day, span[1]))
