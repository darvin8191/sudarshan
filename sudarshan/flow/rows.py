"""Price rows: how tall a row is, which row a price is in, and a minute's rows as bytes (D17). Pure.

Prices are whole paise. A row is the instrument's tick times a round step (1, 2, 5, 10, 20, 50 ...),
chosen from the day's first price and kept for that day (``row_for``). Row ``n`` holds the prices from
``n`` rows up to, not including, ``n + 1`` rows: 24,000.00 to 24,004.90 for NIFTY's future at 5
points. Counted from 0 like that, rows join into wider ones exactly (two of 5 points are one of 10,
with nothing cut in half), which is all the page does with them.
"""

from __future__ import annotations

import math
import struct
from collections.abc import Mapping

FUTURE, OPTION, SHARE = "future", "option", "share"
KINDS = (FUTURE, OPTION, SHARE)
#: A row's height as a part of the price: 5 points on a NIFTY future near 25,000. An option moves far
#: more for its price (a minute is some 3% of an at-the-money premium), so its rows are taller.
PART = {FUTURE: 0.0002, SHARE: 0.0002, OPTION: 0.003}
#: The tick when the master gives none: NSE's usual 5 paise.
USUAL_TICK = 5
_STEPS = tuple(m * 10**e for e in range(7) for m in (1, 2, 5))

#: One packed row: its number, what was sold in it and what was bought in it.
_CELL = struct.Struct("<iQQ")
#: The packing's own version, its first byte.
_V1 = b"\x01"


def paise(value: object) -> int | None:
    """A price in rupees as whole paise; None for anything that is not a price above 0."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return round(value * 100) or None


def row_for(price: int, tick: int, kind: str) -> int:
    """How tall a row is (paise): the tick times the round step that comes nearest, as a ratio, to
    the price's own part. Never less than a tick."""
    tick = tick if tick > 0 else USUAL_TICK
    wanted = price * PART.get(kind, PART[SHARE]) / tick
    if wanted <= 1:
        return tick
    return tick * min(_STEPS, key=lambda step: abs(math.log(step / wanted)))


def row_of(price: int, row: int) -> int:
    return price // row


def pack(cells: Mapping[int, tuple[int, int] | list[int]]) -> bytes:
    """A minute's rows, lowest first: {row: (sold, bought)}."""
    return _V1 + b"".join(_CELL.pack(row, *cells[row]) for row in sorted(cells))


def unpack(blob: bytes) -> dict[int, list[int]]:
    """``pack`` back; ValueError for bytes it did not make."""
    if blob[:1] != _V1 or (len(blob) - 1) % _CELL.size:
        raise ValueError("not a minute's rows")
    return {row: [sold, bought] for row, sold, bought in _CELL.iter_unpack(blob[1:])}
