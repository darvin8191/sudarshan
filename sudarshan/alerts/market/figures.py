"""Figures that are not prices (M10.2 types 5 to 7): open interest, an option's IV, delta. Pure.

No I/O of any kind, as the engine: every input is an argument, every answer a return value, so
the service, the replay check and the golden vectors (tests/vectors/figures.json, which the
phone's form reads too for what it shows of typed text) run the same code.

Units, all whole numbers, so the engine compares integers as it does paise:

- Open interest: the quantity the feed sends. A 0 is "not sent" (feed/protocol.py).
- IV: hundredths of a percent point (18.5% is 1850). The feed's own figure is a fraction (0.185)
  or a percent (18.5); which one is a setting the owner makes after reading one option's IV on a
  trading day, never a guess: with the unit not set there is no IV figure at all.
- Delta: ten-thousandths of its size without the sign (a put's -0.3012 is 3012).

A typed level converts once with Decimal, an upward edge rounded up and a downward edge down, as
a price level does (grain.py).

Open interest change is measured from a base kept for the session: yesterday's last figure when
this alert saw one near that day's close, else the first figure it sees today, with its time, so
every message can say what it counted from.

Build-up joins the price's side against the previous close with the open interest's move:

    price above, open interest up      long build-up
    price below, open interest up      short build-up
    price above, open interest down    short covering
    price below, open interest down    long unwinding

While the price is on the other side (or flat) nothing can fire, however far open interest went.
"""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
from typing import NamedTuple

OI, IV, DELTA = "oi", "iv", "delta"
SOURCES = frozenset({OI, IV, DELTA})
WAITING_OI = "waiting_oi"
WAITING_IV = "waiting_iv"
WAITING_GREEKS = "waiting_greeks"
#: The feed's IV unit is not set (or was taken away): the alert cannot be judged.
IV_UNIT_UNSET = "iv_unit_unset"
#: A fall in open interest that would leave less than 1 cannot be seen (0 is "not sent").
OI_UNREACHABLE = "oi_unreachable"
#: An edge no value reaches.
NEVER = 1 << 62
#: Where a session's base came from: the last figure of the day before, or today's first.
CLOSE, FIRST = "close", "first"
#: Yesterday's last figure is "the close" only when it was seen this near the session's end.
NEAR_CLOSE_MS = 10 * 60_000
IV_UNITS = ("fraction", "percent")
IV_SCALE = {"fraction": 10_000, "percent": 100}
#: Typed levels: an IV from 1 to 300 percent, a delta from 0.05 to 0.95 (without its sign).
IV_RANGE = (Decimal(1), Decimal(300))
DELTA_RANGE = (Decimal("0.05"), Decimal("0.95"))
#: The feed modes by rank, as sudarshan-feed ranks them: a key is claimed in the highest any of
#: its alerts needs.
MODE_RANK = {"ltpc": 0, "option_greeks": 1, "full": 2}
UP, DOWN = 1, -1
#: Build-up state -> (the price's side against the previous close, the way open interest moved).
BUILDUPS = {
    "long_buildup": (UP, UP),
    "short_buildup": (DOWN, UP),
    "short_covering": (UP, DOWN),
    "long_unwinding": (DOWN, DOWN),
}
_SCALES = {IV: 100, DELTA: 10_000}
#: Decimals a typed level keeps: an IV one, a delta two, a percent two.
_PLACES = {IV: Decimal("0.1"), DELTA: Decimal("0.01"), "percent": Decimal("0.01")}


class Base(NamedTuple):
    """What a session's open interest change counts from."""

    session: int
    oi: int
    #: When that figure was seen (epoch ms).
    at: int
    origin: str


def highest(modes) -> str:
    """The highest feed mode of ``modes`` by rank (an unknown one counts as the lowest)."""
    return max(modes, key=lambda mode: MODE_RANK.get(mode, -1))


def _finite(value) -> bool:
    kind = value.__class__  # exact: a bool is not a figure
    return (kind is float or kind is int) and math.isfinite(value)


def oi_of(frame) -> int | None:
    """The frame's open interest; None when it carries none (0 is "not sent")."""
    value = frame.get(OI)
    if not _finite(value) or value <= 0:
        return None
    return round(value) or None


def iv_of(frame, unit: str | None) -> int | None:
    """The frame's IV in hundredths of a percent point; None without a figure or a unit."""
    scale = IV_SCALE.get(unit)
    value = frame.get(IV)
    if scale is None or not _finite(value) or value <= 0:
        return None
    return round(value * scale) or None


def delta_of(frame) -> int | None:
    """The size of the frame's delta in ten-thousandths, without its sign; None when the frame
    has no Greeks or the delta is not a finite number."""
    greeks = frame.get("greeks")
    value = greeks.get(DELTA) if isinstance(greeks, dict) else None
    if not _finite(value):
        return None
    return round(abs(value) * 10_000)


def value(source: str, frame, iv_unit: str | None = None):
    """The figure an alert on ``source`` judges, or the waiting code when the frame has none."""
    if source == OI:
        got = oi_of(frame)
        return WAITING_OI if got is None else got
    if source == IV:
        if iv_unit not in IV_SCALE:
            return IV_UNIT_UNSET
        got = iv_of(frame, iv_unit)
        return WAITING_IV if got is None else got
    got = delta_of(frame)
    return WAITING_GREEKS if got is None else got


def oi_base(
    kept: Base | None,
    session: int,
    last: tuple[int, int | None, int | None],
    previous: int,
    previous_end: int | None,
    oi: int,
    at: int,
) -> Base:
    """The base open interest change counts from in ``session`` (YYYYMMDD).

    ``kept`` is the base the alert holds (in its state, and in market.db across a restart);
    ``last`` what it last saw: (session, open interest, when). ``previous`` is the trading day
    before, ``previous_end`` that day's F&O session end in epoch ms (None: not known).
    """
    if kept is not None and kept.session == session:
        return kept
    seen_session, seen_oi, seen_at = last
    if (
        previous
        and seen_session == previous
        and seen_oi is not None
        and seen_oi > 0
        and seen_at is not None
        and previous_end is not None
        and previous_end - NEAR_CLOSE_MS <= seen_at <= previous_end + NEAR_CLOSE_MS
    ):
        return Base(session, seen_oi, seen_at, CLOSE)
    return Base(session, oi, at, FIRST)


def oi_edges(base: int, percent: Decimal) -> tuple[int, int] | None:
    """(up, down): open interest up ``percent`` from ``base`` rounded up, down rounded down.
    None for a base of 0 (never a division). A fall to under 1 has no edge (-NEVER)."""
    if base <= 0:
        return None
    share = percent / 100
    up = int((base * (1 + share)).to_integral_value(ROUND_CEILING))
    down = int((base * (1 - share)).to_integral_value(ROUND_FLOOR))
    return up, (down if down >= 1 else -NEVER)


def price_side(price: int, close: int) -> int:
    """The last price against the previous close, both in paise: 1 above, -1 below, 0 flat."""
    return (price > close) - (price < close)


def buildup_edges(state: str, edges: tuple[int, int], side: int) -> tuple[int, int]:
    """The open interest edges a build-up alert is judged on: the change rule's own while the
    price is on the state's side, and edges nothing reaches while it is not."""
    wanted, way = BUILDUPS[state]
    if side != wanted:
        return NEVER, -NEVER
    return (edges[0], -NEVER) if way == UP else (NEVER, edges[1])


def change_percent(now: int, base: int) -> Decimal:
    """The move from the base in percent, one decimal, signed: 1420 on 1290 is 10.1."""
    return ((Decimal(now) - base) / base * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)


def level_edges(source: str, level: Decimal) -> tuple[int, int]:
    """A typed IV or delta level as (up, down) edges in the figure's own unit."""
    scaled = level * _SCALES[source]
    return (
        int(scaled.to_integral_value(ROUND_CEILING)),
        int(scaled.to_integral_value(ROUND_FLOOR)),
    )


def snap(what: str, text) -> str | None:
    """What the form shows, and the service stores, for typed text: an IV level with one
    decimal ("18.55" is "18.6"), a delta with two ("0.3" is "0.30", "-0.3" is not taken: it is
    typed without its sign), a percent with at most two ("5", "2.5"). None: not a number."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or text[0] in "+-" or any(ch not in "0123456789." for ch in text):
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    snapped = number.quantize(_PLACES[what], ROUND_HALF_UP)
    if what == "percent":  # no trailing zeros: "5.00" is "5"
        return format(snapped.normalize(), "f")
    return format(snapped, "f")


def in_range(what: str, level: Decimal) -> bool:
    low, high = IV_RANGE if what == IV else DELTA_RANGE
    return low <= level <= high
