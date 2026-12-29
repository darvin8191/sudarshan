"""What Upstox's positions book does not show yet, worked out from its order book (M6.9).

Upstox's positions book can show a fill a minute late. Its order book shows the fill at once, as
``filled_quantity``, and each positions row says how much it has taken in so far today:
``day_buy_quantity`` and ``day_sell_quantity``. For one instrument and product, today's filled
quantity in the order book less the row's own figure is exactly what the row does not show yet:

    unseen = (filled buys - day_buy_quantity) - (filled sells - day_sell_quantity)

and the position held is the row's ``quantity`` plus ``unseen``. No clock is involved, so it holds
however long the positions book lags.

A position converted between products in Upstox's app (MIS to NRML, to carry it overnight) has no
order behind its new row, so the correction is made for the whole instrument across its products
(``held_by_product``): while every product is consistent each is corrected as above; when one is
not, the instrument's net is compared instead.

The positions book must be read first and the order book after it. A fill that lands between the
two reads then shows in the order book and not in the row, and the correction still comes out
right; read the other way round, the row would show a fill the order book did not, and the
difference would come out negative.

A contract the positions do not list at all is another matter (v0.27.0): the order book holds
today's orders only, so what was carried from yesterday is in no book when its row is missing, and
the fills alone would read 65 carried and 65 sold today as "short 65". Upstox lists a new trade
within seconds, so the fills alone size a contract only while every fill of it today is at most
``SHOWS_WITHIN_S`` old (``row_overdue``, the one rule every reader shares); with an older fill
and still no row, nobody can say what is held, and the answer is None: nothing is sent for it.
The time is an argument (``now``); this module reads no clock.

One reader is let past that rule, and only for an order that opens (``closed_out_today``): when
no row lists the contract and today's fills of it come to nothing in every product, an entry is
sized from flat. Whether Upstox keeps the row of a contract bought and sold again today (at
quantity 0) or drops it is not on record in this repository; if it drops it, the rule above would
refuse every later entry of that contract for the day. Nothing that closes or reduces is ever
sized this way (``sudarshan/books/README.md`` has the reasons).

This module reads Upstox's raw rows and performs no I/O. It adds no field to anything
/api/v1/orderbook, /orderstatus or /positionbook return (.claude/rules/sudarshan.md).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

#: How long Upstox's positions may take to show a fill (a minute has been seen), and so how long
#: a contract with no positions row is sized from today's fills alone. The guard's second witness
#: counts a closing fill as not yet shown for the same time (``sudarshan/guard/witness.py``), and
#: an exit that cannot be confirmed is held for it (``exit_guard.EXIT_HOLD_UNCONFIRMED_S``).
SHOWS_WITHIN_S = 150.0

#: The exchanges where nothing is carried overnight as a position (``row_overdue``).
CASH_EXCHANGES = frozenset({"NSE", "BSE"})

_IST = timezone(timedelta(hours=5, minutes=30), "IST")
#: Upstox's forms of a time: "2026-10-26 09:16:03", and "26-Oct-2026 09:16:03" in its docs.
_TIMES = (("%Y-%m-%d %H:%M:%S", 19), ("%d-%b-%Y %H:%M:%S", 20))
#: Upstox's trade list has shown a trade's time with India's offset added twice (its community
#: forum, November 2024, with no fix announced): 17:18:59 for a trade of 11:48:59. A time still to
#: come is read as one of those; this much ahead is only two clocks that disagree.
_OFFSET_TWICE_S = 5.5 * 3600
_CLOCKS_DIFFER_S = 60.0


def _whole(value: Any) -> int | None:
    """A non-negative whole number from a row field, or None when it is missing or not one."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number < 0 or number != int(number):  # NaN, negative, fractional
        return None
    return int(number)


def _signed(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number != int(number):
        return None
    return int(number)


#: Upstox statuses of an order that has reached no fill yet: a rejection, a request still being
#: validated or waiting to be placed, a stop waiting for its trigger. A ``filled_quantity`` Upstox
#: leaves null on one of these reads as 0; on any other status (open, complete, cancelled, a
#: modify or cancel pending, which may have part-filled) it cannot be worked out.
_NOTHING_FILLED_STATUSES = frozenset(
    {
        "REJECTED",
        "VALIDATION PENDING",
        "PUT ORDER REQ RECEIVED",
        "OPEN PENDING",
        "TRIGGER PENDING",
        "AFTER MARKET ORDER REQ RECEIVED",
    }
)


def _filled(order: dict) -> int | None:
    """An order's filled quantity, or None when it cannot be told; null on an order whose status
    says nothing has filled is 0 (release review v0.4.1, L6)."""
    filled = _whole(order.get("filled_quantity"))
    if filled is not None or order.get("filled_quantity") is not None:
        return filled
    status = str(order.get("status") or "").strip().upper().replace("_", " ")
    return 0 if status in _NOTHING_FILLED_STATUSES else None


def _product(row: dict) -> str:
    return str(row.get("product") or "").strip().upper()


def moment(row: dict) -> float | None:
    """The time the exchange last touched an order, or made a trade (``exchange_timestamp``, read
    as India's time), in epoch seconds; None when the row does not say."""
    text = str(row.get("exchange_timestamp") or "").strip().replace("T", " ")
    for form, length in _TIMES:
        try:
            return datetime.strptime(text[:length], form).replace(tzinfo=_IST).timestamp()
        except ValueError:
            continue
    return None


def age(row: dict, now: float) -> float | None:
    """How many seconds before ``now`` (epoch seconds) ``moment`` was; None when the row does not
    say, or names a time further ahead than a doubled offset or two clocks explain."""
    at = moment(row)
    if at is None:
        return None
    for seconds in (now - at, now - at + _OFFSET_TWICE_S):
        if seconds >= -_CLOCKS_DIFFER_S:
            return seconds
    return None


def row_overdue(
    positions: Iterable[dict], orders: Iterable[dict] | None, token: str, now: float | None
) -> bool:
    """Whether what is held of an instrument cannot be told because its positions row is overdue:
    the positions list it in no product, today's orders show a fill of it, and one of those fills
    is older than ``SHOWS_WITHIN_S``, has no time that can be read, or there is no clock
    (``now`` None). Upstox has then had the time it takes to list the trade and lists nothing, so
    the row is missing, not late, and what the day began with is in no book. False while every
    fill is fresh (a position opened a moment ago is sized from its fills), when a row lists the
    instrument in any product, and when nothing has filled (nothing traded, nothing to doubt).
    False as well for a share on NSE or BSE (the order rows' ``exchange``): nothing is carried
    there as a position (an intraday one is closed by the evening, a delivery one becomes a
    holding), so today's fills are all a position of it can be made of, however old they are."""
    if orders is None or not token:
        return False
    for row in positions:
        if isinstance(row, dict) and str(row.get("instrument_token") or "").strip() == token:
            return False
    overdue = False
    for order in each_once(orders):
        if not isinstance(order, dict) or str(order.get("instrument_token") or "").strip() != token:
            continue
        if str(order.get("exchange") or "").strip().upper() in CASH_EXCHANGES:
            return False
        if not _filled(order):
            continue  # nothing filled, or untold: an untold fill is unsized on its own account
        seconds = None if now is None else age(order, now)
        if seconds is None or seconds > SHOWS_WITHIN_S:
            overdue = True
    return overdue


def closed_out_today(positions: Iterable[dict], orders: Iterable[dict] | None, token: str) -> bool:
    """Whether an instrument no positions row lists was traded today and closed out again: the
    order book was read, every order of it says its side, its product and what it filled,
    something filled, and in each product the fills bought as much as they sold.

    For an order that opens a position and for nothing else: it then goes as from flat, as a
    smart order sized from the rows alone always has. What it cannot rule out is a position
    carried from yesterday whose row Upstox does not show (the reason for ``row_overdue``); an
    entry sent beside one adds to it or reduces it, where an exit sized that way would open a
    position nobody asked for. False for anything it cannot tell."""
    if orders is None or not token:
        return False
    for row in positions:
        if isinstance(row, dict) and str(row.get("instrument_token") or "").strip() == token:
            return False
    net: dict[str, int] = {}
    traded = False
    for order in each_once(orders):
        if not isinstance(order, dict) or str(order.get("instrument_token") or "").strip() != token:
            continue
        filled = _filled(order)
        side = str(order.get("transaction_type") or "").strip().upper()
        product = _product(order)
        if filled is None or side not in ("BUY", "SELL") or not product:
            return False
        traded = traded or filled > 0
        net[product] = net.get(product, 0) + (filled if side == "BUY" else -filled)
    return traded and not any(net.values())


def filled_today(orders: Iterable[Any], token: str, side: str) -> int | None:
    """How much of an instrument has filled today on ``side`` (BUY or SELL), in all its products, by the
    order book's rows; None when an order of it does not say its side or what it filled."""
    total = 0
    for order in each_once(orders):
        if not isinstance(order, dict) or str(order.get("instrument_token") or "").strip() != token:
            continue
        filled = _filled(order)
        way = str(order.get("transaction_type") or "").strip().upper()
        if filled is None or way not in ("BUY", "SELL"):
            return None
        total += filled if way == side else 0
    return total


def each_once(orders: Iterable[Any]) -> list[Any]:
    """SUDARSHAN M5.13 (v0.26.0): each order once, by its id, as the row that shows the larger
    fill. Upstox documents one row an order; one listed twice would count its fill twice, and an
    exit sized on that sells twice what is held."""
    kept: dict[object, Any] = {}
    for at, order in enumerate(orders):
        orderid = str(order.get("order_id") or "").strip() if isinstance(order, dict) else ""
        before = kept.get(orderid or at)
        if before is None or _shown(order) > _shown(before):
            kept[orderid or at] = order
    return list(kept.values())


def _shown(order: Any) -> int:
    filled = _filled(order) if isinstance(order, dict) else None
    return -1 if filled is None else filled


def held_by_product(
    positions: Iterable[dict], orders: Iterable[dict] | None, token: str, now: float | None = None
) -> dict[str, int] | None:
    """The signed quantity held in each product of one instrument, from Upstox's raw rows.

    Args:
        positions: Upstox's short-term positions rows (any instrument; the instrument's own are
            taken), read before ``orders``.
        orders: Every raw row of Upstox's order book for today (any status: a cancelled order
            may have part-filled), read after the positions; None when it was not read.
        token: The instrument's token.
        now: The time in epoch seconds, asked only for an instrument no row lists; None (no
            clock) sizes no such instrument from its fills.

    Returns:
        ``{product: quantity}`` for every product the instrument has a row or an order in (a
        product with an order and no row stands for a row that shows nothing yet); None when it
        cannot be worked out: a field is missing or not a number, an order of the instrument
        names no side, product or filled quantity (a null filled quantity on an order whose
        status says nothing has filled yet reads as 0), the figures do not add up, or no row
        lists the instrument and a fill of it is not fresh (``row_overdue``).

    A row lags the fills, by a second or by a minute. When every product is consistent (no row
    shows more bought or sold today than the order book lists), each product's quantity is its
    row's plus what the order book's fills added since: for one product,

        held = quantity + (filled buys - day_buy_quantity) - (filled sells - day_sell_quantity)

    A conversion between products (Upstox's app, MIS to NRML) moves quantity from one row to the
    other without any order, so the rows' day figures stop matching the orders product by product.
    Then, and only then, the instrument's net is compared across its products: when the rows'
    day figures and the order book's fills add up to the same net, the rows are up to date and
    every row's quantity is used as read; when they do not, a fill the rows do not show yet cannot
    be placed in a product, and the answer is None.
    """
    if orders is None or not token:
        return None
    positions, orders = list(positions), list(orders)
    if row_overdue(positions, orders, token, now):
        return None  # no row, and not for want of time: the fills alone cannot say what is held
    rows: dict[str, dict] = {}
    for row in positions:
        if not isinstance(row, dict) or str(row.get("instrument_token") or "").strip() != token:
            continue
        product = _product(row)
        if not product or product in rows:
            return None  # no product, or two rows for one product: which is which?
        rows[product] = row
    bought: dict[str, int] = {}
    sold: dict[str, int] = {}
    for order in each_once(orders):
        if not isinstance(order, dict) or str(order.get("instrument_token") or "").strip() != token:
            continue
        filled = _filled(order)
        side = str(order.get("transaction_type") or "").strip().upper()
        product = _product(order)
        if filled is None or side not in ("BUY", "SELL") or not product:
            return None
        book = bought if side == "BUY" else sold
        book[product] = book.get(product, 0) + filled
    figures: dict[str, tuple[int, int, int, int, int]] = {}
    for product in sorted({*rows, *bought, *sold}):
        row = rows.get(product)
        if row is None:
            quantity = day_buy = day_sell = 0
        else:
            quantity = _signed(row.get("quantity"))
            day_buy = _whole(row.get("day_buy_quantity"))
            day_sell = _whole(row.get("day_sell_quantity"))
            if quantity is None or day_buy is None or day_sell is None:
                return None
        figures[product] = (
            quantity,
            day_buy,
            day_sell,
            bought.get(product, 0),
            sold.get(product, 0),
        )
    if all(
        buys >= day_buy and sells >= day_sell
        for _q, day_buy, day_sell, buys, sells in figures.values()
    ):
        return {
            product: quantity + (buys - day_buy) - (sells - day_sell)
            for product, (quantity, day_buy, day_sell, buys, sells) in figures.items()
        }
    if len(figures) < 2:
        return None  # nothing was converted: the row shows more than the order book does
    rows_net = sum(day_buy - day_sell for _q, day_buy, day_sell, _b, _s in figures.values())
    book_net = sum(buys - sells for _q, _db, _ds, buys, sells in figures.values())
    if rows_net != book_net:
        return None
    return {product: quantity for product, (quantity, *_rest) in figures.items()}


def held_for(
    positions: Iterable[dict],
    orders: Iterable[dict] | None,
    token: str,
    product: str,
    now: float | None = None,
) -> int | None:
    """``held_by_product`` for one product: 0 for one the instrument has no row or order in;
    None when it cannot be worked out."""
    held = held_by_product(positions, orders, token, now)
    if held is None:
        return None
    return held.get(str(product or "").strip().upper(), 0)


def held_each(positions: list[dict], orders: Iterable[dict] | None) -> list[int | None]:
    """The signed quantity held for each raw positions row, in order, from the rows of all its
    instrument's products (``held_by_product``); None for a row that cannot be worked out."""
    orders = None if orders is None else list(orders)
    by_token: dict[str, dict[str, int] | None] = {}
    out: list[int | None] = []
    for row in positions:
        if not isinstance(row, dict):
            out.append(None)
            continue
        token = str(row.get("instrument_token") or "").strip()
        if token not in by_token:
            by_token[token] = held_by_product(positions, orders, token)
        held = by_token[token]
        out.append(None if held is None else held.get(_product(row)))
    return out


def unlisted_nets(
    positions: Iterable[dict], orders: Iterable[dict] | None, now: float | None = None
) -> list[tuple[str, str, str, str, int | None]]:
    """The instruments and products traded today that have no positions row, with what is held.

    A position bought a second ago can be in the order book before Upstox's positions list it,
    and a book of rows cannot name it. Only the order book's filled quantities are used, and for
    an instrument no row lists in any product only while every fill of it is fresh
    (``row_overdue``): past that it is named with None, whatever its fills net to, 0 included,
    because what was carried from yesterday is in no book.

    Args:
        positions: Every raw row of Upstox's positions book.
        orders: Every raw row of the order book for today, or None when it could not be read.
        now: The time in epoch seconds; None (no clock) sizes no instrument without a row.

    Returns:
        One (exchange, trading symbol, token, product letter, held) per instrument and product
        whose fills net to something and that no positions row carries; ``held`` is the signed
        quantity held in that product, counted across the instrument's products as
        ``held_by_product`` does (so a conversion that moved the quantity to another product's
        row leaves nothing here), or None when the instrument's figures cannot be worked out
        (an order row of it with no usable field, or rows that do not add up): then something is
        held with no row and nobody can say how much. An order whose filled quantity cannot be
        told (``_filled``: null on a status that may have filled, such as complete) names its
        instrument and product with None, whatever the other orders net to: it may hold
        something, and an unknown fill is not a fill of 0. Orders with no usable token, product
        or side are left out.
    """
    if orders is None:
        return []
    positions, orders = list(positions), list(orders)
    listed = {
        (str(row.get("instrument_token") or "").strip(), _product(row))
        for row in positions
        if isinstance(row, dict)
    }
    nets: dict[tuple[str, str], int] = {}
    unknown: set[tuple[str, str]] = set()  # a fill of it cannot be told
    names: dict[tuple[str, str], tuple[str, str]] = {}
    for order in each_once(orders):
        if not isinstance(order, dict):
            continue
        token = str(order.get("instrument_token") or "").strip()
        product = _product(order)
        filled = _filled(order)
        side = str(order.get("transaction_type") or "").strip().upper()
        if not token or not product or side not in ("BUY", "SELL"):
            continue
        key = (token, product)
        if filled is None:
            unknown.add(key)
        else:
            nets[key] = nets.get(key, 0) + (filled if side == "BUY" else -filled)
        names[key] = (
            str(order.get("exchange") or "").strip().upper(),
            str(order.get("tradingsymbol") or "").strip(),
        )
    out = []
    for token, product in names:
        if (token, product) in listed:
            continue
        if (token, product) in unknown:
            out.append((*names[(token, product)], token, product, None))
            continue
        if row_overdue(positions, orders, token, now):
            # Named even when its fills net to 0: sold today what was carried, and still short of
            # a row, reads as flat from the fills and may be anything.
            out.append((*names[(token, product)], token, product, None))
            continue
        if nets[(token, product)] == 0:
            continue
        # A conversion moves quantity to another product's row: what is held in this product,
        # counted across the instrument's products, is what is left out. When the instrument's
        # figures cannot be worked out, the fills still show a position with no row, of a size
        # nobody can confirm: it is named, with None, so no Exit all can answer success over it.
        held = held_by_product(positions, orders, token, now)
        if held is None:
            out.append((*names[(token, product)], token, product, None))
        elif held.get(product, 0) != 0:
            out.append((*names[(token, product)], token, product, held[product]))
    return out
