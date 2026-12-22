"""Is there a position behind this order? What Upstox's three lists show together (M5.13).

Under the kill switch, or on a locked day, the gate lets an order go only when it closes a
position, so it has to know the position. A wrong yes opens one while new risk is refused; a wrong
no leaves the owner holding a position SUDARSHAN will not close. The caller's own word for it (an
order called an exit) is never taken: only Upstox's lists are.

- The positions list shows what is held, and can be a minute behind a fill.
- The order list shows each fill at once, as an order's filled quantity
  (``sudarshan.books.fills`` corrects a positions row by it). It can fail to answer, and Upstox can
  leave the filled quantity of an order out.
- The trade list shows each execution. It is the second witness, asked only when the first two
  leave a doubt it can settle, so an ordinary order costs no extra read.

What stays in doubt is never taken for a position; where Upstox's behaviour is not known, the
reading that cannot open one is taken:

``ORDERS_UNREAD``  neither the order list nor the trade list answered (when the trade list does,
                   the day's trades stand in for the orders). Only what a row shows can be closed.
``NOT_SIZED``      the lists do not add up for this instrument: an order with no filled quantity
                   that its trades cannot fill in, or a conversion in Upstox's app beside a fill
                   its row does not show yet. A row then counts for what surely remains of it
                   (``_surely_left``).
``CONVERTED``      today's fills leave something in a product the positions do not list, while they
                   list the instrument in another product. It was bought a moment ago, or it was
                   converted in Upstox's app, which leaves no order behind: nothing tells them
                   apart, and an exit in the old product would open the other side. Nothing goes in
                   that product; what is held in the listed one can (``Reading.elsewhere``).

A doubt is said in the refusal (``words.not_known_exit``), with what can be done. README.md holds
the table of cases, tests/witness_vectors.json each of them as raw rows.

Pure: no I/O, no clock (``now`` arrives as an argument), no logging.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sudarshan.books import fills

from . import rules

#: How long Upstox's positions may take to show a fill: the time an exit that cannot be confirmed
#: is held for (sudarshan/books/exit_guard.EXIT_HOLD_UNCONFIRMED_S). A minute has been seen.
SHOWS_WITHIN_S = 150.0

ORDERS_UNREAD, NOT_SIZED, CONVERTED = "orders_unread", "not_sized", "converted"
DOUBTS = (ORDERS_UNREAD, NOT_SIZED, CONVERTED)
#: The products an order can be sent in (rules.UPSTOX_PRODUCTS); Upstox has others (MTF, CO).
_NAMED = frozenset(rules.UPSTOX_PRODUCTS.values())

_IST = timezone(timedelta(hours=5, minutes=30), "IST")
#: Upstox's forms of a time: "2026-10-26 09:16:03", and "26-Oct-2026 09:16:03" in its docs.
_TIMES = (("%Y-%m-%d %H:%M:%S", 19), ("%d-%b-%Y %H:%M:%S", 20))
#: Upstox's trade list has shown a trade's time with India's offset added twice (its community
#: forum, November 2024, with no fix announced): 17:18:59 for a trade of 11:48:59. A time still to
#: come is read as one of those; this much ahead is only two clocks that disagree.
_OFFSET_TWICE_S = 5.5 * 3600
_CLOCKS_DIFFER_S = 60.0


@dataclass(frozen=True)
class Reading:
    """What is held in one instrument and product: the signed quantity the order is judged on;
    what could not be told, or "" when the lists settle it; and, for ``CONVERTED``, what the order's
    side could close in the products that are listed (Upstox's letter: a quantity)."""

    position: int
    doubt: str = ""
    elsewhere: dict[str, int] = field(default_factory=dict)


def _word(value: object) -> str:
    return str(value or "").strip().upper()


def _text(row: dict, name: str) -> str:
    return str(row.get(name) or "").strip()


def _of(rows: Iterable[dict], token: str) -> list[dict]:
    return [r for r in rows if isinstance(r, dict) and _text(r, "instrument_token") == token]


def _closes(side: int | None, quantity: int) -> bool:
    """Whether an order on ``side`` takes ``quantity`` (signed) down."""
    return bool(side and quantity) and (side > 0) != (quantity > 0)


def first_look(
    rows: list, orders: list | None, token: str, product: str, side: int | None = None
) -> Reading:
    """The position as the positions list and the order list show it.

    Args:
        rows: Upstox's raw positions rows, read before ``orders``.
        orders: Its raw order rows for today; None when they could not be read.
        token: The instrument's key.
        product: Upstox's product letter, I or D.
        side: The order's side: one that would add to what is held in a product no row lists
            leaves no doubt to settle.

    Raises:
        ValueError: A row about this position carries a quantity that cannot be read.
    """
    shown = rules.upstox_position(rows, token, product)
    if orders is None:
        return Reading(shown, ORDERS_UNREAD)
    held = fills.held_by_product(rows, _orders_once(_of(orders, token)), token)
    if held is None:
        return Reading(shown, NOT_SIZED)
    listed = {_word(row.get("product")) for row in _of(rows, token)}
    left = held.get(product, 0)
    if product in listed or not listed:
        return Reading(left)
    if not _closes(side, left):
        return Reading(0)
    others = {p: abs(q) for p, q in held.items() if p in listed & _NAMED and _closes(side, q)}
    return Reading(0, CONVERTED, others)


def second_look(
    rows: list,
    orders: list | None,
    trades: list | None,
    token: str,
    product: str,
    side: int | None,
    now: float,
) -> Reading:
    """The same, with the trade list asked as well (``trades`` None: it could not be read) and
    ``now``, the time in epoch seconds."""
    mine = None if trades is None else _once(_of(trades, token))
    told = orders
    if mine is not None:
        told = as_orders(mine) if orders is None else with_trades(orders, mine, token)
    reading = first_look(rows, told, token, product, side)
    if reading.doubt != NOT_SIZED:
        return reading
    left = _surely_left(rows, told, mine, token, product, reading.position, now)
    return Reading(left, NOT_SIZED)


def _orders_once(orders: list[dict]) -> list[dict]:
    """Each order once, by its id, as the row that shows the larger fill: Upstox documents one row
    an order, and one listed twice would count its fill twice."""
    kept: dict[object, dict] = {}
    for at, order in enumerate(orders):
        key = _text(order, "order_id") or at
        before = kept.get(key)
        if before is None or _known(order) > _known(before):
            kept[key] = order
    return list(kept.values())


def _known(order: dict) -> int:
    filled = fills._filled(order)
    return -1 if filled is None else filled


# -- the trade list as fills --------------------------------------------------------------------


def _once(trades: list[dict]) -> list[dict]:
    """Each execution once, by its order and trade id: one listed twice would count a position
    twice, and an exit of twice the position opens the other side."""
    seen: set[tuple[str, str]] = set()
    out = []
    for trade in trades:
        key = (_text(trade, "order_id"), _text(trade, "trade_id"))
        if key[1] and key in seen:
            continue
        seen.add(key)
        out.append(trade)
    return out


def as_orders(trades: Iterable[dict]) -> list[dict]:
    """Trades as order rows that have filled, the shape ``sudarshan.books.fills`` reads. A trade
    with no quantity is an order whose fill cannot be told, never one of 0."""
    return [
        {
            "order_id": trade.get("order_id"),
            "instrument_token": trade.get("instrument_token"),
            "product": trade.get("product"),
            "transaction_type": trade.get("transaction_type"),
            "status": "complete",
            "filled_quantity": trade.get("quantity"),
            "exchange_timestamp": trade.get("exchange_timestamp"),
        }
        for trade in trades
        if isinstance(trade, dict)
    ]


def with_trades(orders: Iterable[dict], trades: Iterable[dict], token: str) -> list[dict]:
    """``orders`` with each fill of ``token`` at least what the trade list shows for that order.

    An order Upstox gives no filled quantity takes its trades' total. With no trade it has filled
    nothing, unless it is complete: a complete order has filled, so the trade list is behind and
    its fill stays untold. Trades are matched by order id alone; one on an order the order list
    does not carry is left out, never added beside it."""
    traded: dict[str, int | None] = {}
    for trade in trades:
        order_id = _text(trade, "order_id")
        quantity, before = fills._whole(trade.get("quantity")), traded.get(order_id, 0)
        traded[order_id] = None if quantity is None or before is None else before + quantity
    out = []
    for order in orders:
        if not isinstance(order, dict) or _text(order, "instrument_token") != token:
            out.append(order)
            continue
        order_id = _text(order, "order_id")
        filled, shown = fills._filled(order), traded.get(order_id, 0)
        if filled is not None:
            filled = max(filled, shown or 0)
        elif order_id in traded or _word(order.get("status")) != "COMPLETE":
            filled = shown
        out.append(order if filled is None else {**order, "filled_quantity": filled})
    return out


# -- a row that does not add up with the fills ---------------------------------------------------


def _surely_left(
    rows: list,
    orders: list,
    trades: list | None,
    token: str,
    product: str,
    shown: int,
    now: float,
) -> int:
    """What surely remains of the ``shown`` quantity of a row that does not add up with the day's
    fills: less every fill on its closing side the row may not have taken in yet. That is the
    larger of two figures, for a conversion may be counted among a row's own day figures: the
    closing fills beyond what the row says closed today, and those of the last ``SHOWS_WITHIN_S``
    (or of a time that cannot be read). An order whose fill is untold counts as filled whole."""
    if not shown:
        return 0
    closing = [
        order
        for order in _orders_once(_of(orders, token))
        if _word(order.get("product")) == product
        and _closes(rules.side_of(order.get("transaction_type")), shown)
    ]
    closed = sum(_most_filled(order, abs(shown)) for order in closing)
    figure = "day_sell_quantity" if shown > 0 else "day_buy_quantity"
    taken_in = sum(
        fills._whole(row.get(figure)) or 0
        for row in _of(rows, token)
        if _word(row.get("product")) == product
    )
    timed = closing
    if trades is not None:
        timed = [
            each
            for each in as_orders(trades)
            if _word(each["product"]) == product
            and _closes(rules.side_of(each["transaction_type"]), shown)
        ]
    lately = 0
    for each in timed:
        age = _age(each, now)
        if age is None or age <= SHOWS_WITHIN_S:
            lately += _most_filled(each, abs(shown))
    left = max(0, abs(shown) - max(closed - taken_in, lately, 0))
    return left if shown > 0 else -left


def _most_filled(order: dict, whole: int) -> int:
    """An order's fill, or the most it can be when Upstox does not say."""
    filled = fills._filled(order)
    if filled is not None:
        return filled
    asked = fills._whole(order.get("quantity"))
    return whole if asked is None else asked


def _age(row: dict, now: float) -> float | None:
    """How many seconds ago the exchange last touched an order, or made a trade; None when the
    row does not say."""
    text = _text(row, "exchange_timestamp").replace("T", " ")
    for form, length in _TIMES:
        try:
            at = datetime.strptime(text[:length], form).replace(tzinfo=_IST).timestamp()
        except ValueError:
            continue
        for age in (now - at, now - at + _OFFSET_TWICE_S):
            if age >= -_CLOCKS_DIFFER_S:
                return age
        return None  # further ahead than either reading explains
    return None
