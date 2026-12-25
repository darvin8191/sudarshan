"""One position held (M10.2, D9): its profit or loss at a price, and whether it is still the
position an alert was set on. Pure: no I/O, no clock; positions.py reads the books.

**The figure** is the one the Positions page shows (``frontend/src/sudarshan/books/prices.ts``, the
same cases in ``tests/vectors/position.json``): the book's own profit or loss for the row, as Upstox
(or the sandbox) worked it out, moved by what the price has done since the book was read:

    now = the book's P&L + (last trade - the price in the book) x quantity

Whatever the broker counted is still in it: what was booked on the row today, and how a position
carried from yesterday is priced. When the book gave no price or no P&L of its own, it is what was
booked today plus (last trade - average price) x quantity, as on the page. With no average price the
page's figure stands still, so it cannot be followed and there is none here.

**The position** is one contract in one product, in one book (Live or the sandbox), for as long as it
is never flat. A ``Tie`` is what an alert last knew of it: the quantity, and what had been bought and
sold in it that day. ``follow`` compares it with the next look at the books:

- to close 65 held, at least 65 must have traded the other way. Fewer have: it is the same position,
  larger or smaller, however often it was added to or part closed;
- nothing is held: it was closed. The other side is held: it was closed and turned;
- the same side is held and enough traded to have closed it between the two looks: the fills heard on
  the order stream, in the order they came, say whether it was ever flat. When they do not add up to
  what the books show, that is not known, and an alert never carries over to what may be a new
  position: it ends, and says so;
- it is gone and no order of today's closed it: converted to another product, or moved to holdings; or,
  when the last look was on an earlier day, closed after that look: that day's orders are in no book now.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple

LIVE, SANDBOX = "live", "sandbox"
#: Why an alert's position is no longer the one it was set on (End.code).
CLOSED, TURNED, REOPENED, GONE = (
    "position_closed", "position_turned", "position_reopened", "position_gone",
)  # fmt: skip


class Row(NamedTuple):
    """One position as a look at the books gave it: what every tick's figure is worked out from."""

    quantity: int
    average: Decimal
    #: The book's own profit or loss, and the price it was worked out at; None when it gave none.
    pnl: Decimal | None
    ltp: Decimal | None
    #: What the sandbox says was booked on the row today (Upstox's is inside ``pnl``).
    realised: Decimal = Decimal(0)
    #: The contract's multiplier (1 for every Indian contract: a quantity counts units).
    lot: Decimal = Decimal(1)
    #: When the books were read (epoch ms).
    at: int = 0


class Look(NamedTuple):
    """What one settled read of the books said of an alert's position."""

    session: int
    quantity: int
    #: Units filled today in this contract and product, on each side.
    bought: int
    sold: int
    at: int


#: What an alert last knew of its position is the last look it was followed by.
Tie = Look


class Fill(NamedTuple):
    """One fill heard on the order stream: when, and the units it moved (sold: below 0)."""

    at: int
    units: int


class End(NamedTuple):
    """The position the alert was set on is no more: why, when if that is known, and what is held
    in its place now (0: nothing)."""

    code: str
    at: int | None
    quantity: int
    #: The last look that still showed it, when that was on an earlier day: what became of it after
    #: that look is in no book any more. None: today's own orders were asked.
    seen: int | None = None


def _number(value) -> Decimal | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return Decimal(repr(number)) if math.isfinite(number) else None


def _positive(value) -> Decimal | None:
    number = _number(value)
    return number if number is not None and number > 0 else None


def row_of(raw: Mapping, at: int = 0) -> Row | None:
    """A row of OpenAlgo's position book, read at ``at``; None when its quantity cannot be read."""
    quantity = _number(raw.get("quantity"))
    if quantity is None or quantity != int(quantity):
        return None
    lot = raw.get("lot_size")
    return Row(
        int(quantity),
        _positive(raw.get("average_price")) or Decimal(0),
        _number(raw.get("pnl")),
        _positive(raw.get("ltp")),
        _number(raw.get("today_realized_pnl")) or Decimal(0),
        Decimal(1) if lot is None else _number(lot) or Decimal(0),
        at,
    )


def pnl_at(row: Row, price: int) -> int | None:
    """The row's profit (or loss, below 0) in paise with the last trade at ``price`` paise, as the
    Positions page shows it; None when it cannot be followed (see the module's text)."""
    if not row.quantity or row.average <= 0:
        return None
    now = Decimal(price) / 100
    if row.pnl is None or row.ltp is None:
        rupees = row.realised + (now - row.average) * row.quantity * row.lot
    else:
        rupees = row.pnl + (now - row.ltp) * row.quantity * row.lot
    return int((rupees * 100).to_integral_value(ROUND_HALF_UP))


def follow(tie: Tie, look: Look, heard: Iterable[Fill] = ()) -> Tie | End | None:
    """The next ``Tie`` while ``look`` still shows the position ``tie`` knew, or its ``End``; None
    when the books read are older than what the alert knew, which says nothing.

    ``heard``: the fills the order stream told, oldest first; those before ``tie`` count for nothing,
    and one of its very moment came after it (positions.py lets go of what a look has settled)."""
    side = 1 if tie.quantity > 0 else -1
    before = tie if tie.session == look.session else tie._replace(bought=0, sold=0)
    bought, sold = look.bought - before.bought, look.sold - before.sold
    if bought < 0 or sold < 0:
        return None
    if (sold if side > 0 else bought) < abs(tie.quantity):  # too little to have closed it
        if look.quantity * side > 0:
            return look
        return End(GONE, None, look.quantity, tie.at if tie.session != look.session else None)
    heard = [fill for fill in heard if fill.at >= tie.at]
    flat = _flat_at(tie.quantity, heard)
    if look.quantity == 0:
        return End(CLOSED, flat, 0)
    if look.quantity * side < 0:
        return End(TURNED, flat, look.quantity)
    told = (sum(f.units for f in heard if f.units > 0) == bought
            and -sum(f.units for f in heard if f.units < 0) == sold)  # fmt: skip
    if told and flat is None:
        return look  # added to first, then part closed: it was never flat
    return End(REOPENED, flat, look.quantity)


def _flat_at(quantity: int, heard: Iterable[Fill]) -> int | None:
    """When the fills heard first brought ``quantity`` to nothing or past it; None: never."""
    held = quantity
    for fill in heard:
        held += fill.units
        if held * quantity <= 0:
            return fill.at
    return None
