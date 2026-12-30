"""Which order left working may be cancelled by itself once its position is closed (M5.20, N10.4).

A stop and a target placed by hand for one position are two separate orders. When one fills and
closes the position, the other still works and would open a new one. ``sudarshan.books.cover``
says which orders are left; this module says which of them SUDARSHAN may cancel without asking,
which is far fewer. The table of cases is ``sudarshan/books/tests/vectors/leftover_cancel.json``
and, in words, ``sudarshan/books/LEGS.md``.

It performs no I/O and reads no clock: the books, read fresh, and the time are arguments. When
anything is in doubt the order is left alone, with why; the owner is told of it either way.

An order is cancelled only when every one of these holds:

- nothing is held of the instrument in any product, as the books read now say, and the positions
  themselves list the instrument in the product of the order that closed it. A row that is
  missing is never read as "nothing held": Upstox can answer the positions with success and no
  row, and what was carried from yesterday is then in no book at all (v0.27.0 review 1);
- the order that closed it is a stop or a target (SL, SL-M or LIMIT) the owner placed himself,
  from the app's own screens or in Upstox's app, or the exit of the server's watch on that
  position (``sudarshan/bracket``: his stop or target, sent at market); it has ended, and its
  fill took the position to zero, no longer than ``FRESH_S`` ago;
- the order left is on the same side and in the same product, waits at the exchange (open, or
  for its trigger), was placed by the owner himself, and is no leg of a GTT or a cover order,
  which Upstox ends itself;
- it was placed while that very position was open: not before it was opened, nor after it was
  closed (a new trade), nor changed since the close;
- it is for no more than was held while it worked, counted together with every other order of its
  kind that worked beside it. Two stops for more than was held cannot both be the position's
  stop, and nothing says which one is meant for a new trade, so neither is cancelled.

Shares held for delivery (CNC on NSE and BSE) are never judged: what is held of them is not in
the positions.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field

#: How long after the closing fill an order left may still be cancelled by itself. Past it the
#: owner has seen the fill, and an order still there may be there because he wants it.
FRESH_S = 180.0

STOP, LIMIT, MARKET = "stop", "limit", "market"
#: An order's state, as far as this rule needs it: resting at the exchange, ended with whatever
#: it filled, or on its way between the two (being placed, changed or cancelled).
WORKING, COMPLETE, CANCELLED, REJECTED, CHANGING = (
    "working",
    "complete",
    "cancelled",
    "rejected",
    "changing",
)
#: Who placed an order: a screen of this app, Upstox's own app, the server's watch on a position
#: (its exit), a strategy, an alert or a script (``OTHER``), or nobody can say.
APP, UPSTOX_APP, WATCH, OTHER, UNKNOWN = "app", "upstox_app", "watch", "other", "unknown"
HIS_OWN = (APP, UPSTOX_APP)
CASH_EXCHANGES = frozenset({"NSE", "BSE"})

#: What the books say of the instrument as a whole.
READY = "ready"  # closed by a stop or a target of his: each order left has its own verdict
UNCHECKED = "unchecked"  # it cannot be worked out just now: ask again
HELD = "held"  # something is held: nothing is left over
NOT_A_PAIR = "not_a_pair"  # not closed by a stop or a target of his

#: Why an order left is not cancelled.
LATER = "later"  # placed after the position was closed: a new trade
EARLIER = "earlier"  # placed before that position was opened, or for one before it
CHANGED = "changed"  # changed after the position was closed
MORE = "more"  # for more than was held, alone or with others of its kind
OTHER_PRODUCT = "other_product"
NOT_HIS = "not_his"  # a strategy's, an alert's or a script's
NOT_KNOWN = "not_known"  # who placed it, or when, cannot be told
LINKED = "linked"  # a leg of a GTT or a cover order: Upstox ends it itself
MOVING = "moving"  # being placed, changed or cancelled at this moment
BY_HAND = "by_hand"  # the position was closed at market, not by a stop or a target
CLOSED_BY_OTHER = "closed_by_other"  # by a strategy's, an alert's or a script's order
CLOSED_BY_UNKNOWN = "closed_by_unknown"  # who placed the order that closed it cannot be told
STALE = "stale"  # closed longer ago than FRESH_S
DELIVERY = "delivery"


@dataclass(frozen=True)
class Order:
    """One of the instrument's orders today, in the app's words."""

    id: str
    side: str  # BUY or SELL
    kind: str  # STOP, LIMIT or MARKET
    product: str
    quantity: int
    filled: int
    state: str
    placed_at: float | None = None
    changed_at: float | None = None
    source: str = UNKNOWN
    linked: bool = False  # a leg of a GTT or a cover order


@dataclass(frozen=True)
class Fill:
    """One trade of the instrument today."""

    order_id: str
    side: str
    product: str
    quantity: int
    at: float


@dataclass(frozen=True)
class Verdict:
    """What the books say, and what may be done with each order left.

    ``closed_by`` is the order whose fill closed the position; ``cancel`` the orders that may be
    cancelled; ``left`` the others still working on its side, each with why it is not.
    """

    state: str
    closed_by: str = ""
    cancel: tuple[str, ...] = ()
    left: Mapping[str, str] = field(default_factory=dict)


def _sign(side: str) -> int:
    return {"BUY": 1, "SELL": -1}.get(side, 0)


def judge(
    exchange: str,
    held: Mapping[str, int] | None,
    orders: Iterable[Order],
    fills: Iterable[Fill],
    now: float,
    listed: Collection[str] | None = None,
) -> Verdict:
    """Which of one instrument's orders may be cancelled by itself now (see the module's text).

    Args:
        exchange: The instrument's exchange.
        held: The signed quantity held in each product, worked out from the books read fresh
            (``sudarshan.books.fills.held_by_product``); None when it cannot be.
        orders: Every order of the instrument today, whatever became of it.
        fills: Every trade of the instrument today.
        now: The time, on the clock of the orders' and the trades' own times (epoch seconds).
        listed: The products the positions, as read, list the instrument in (a row at 0 counts).
            When the closing order's product is not among them the answer is ``UNCHECKED``: the
            day's fills alone cannot say what the day began with. None only for a caller with no
            positions rows to name (the rule's own tables).
    """
    orders, fills = list(orders), list(fills)
    if held is None:
        return Verdict(UNCHECKED)
    if any(held.values()):
        return Verdict(HELD)
    by_id = {order.id: order for order in orders}
    if len(by_id) != len(orders) or not _adds_up(by_id, fills):
        return Verdict(UNCHECKED)
    if not fills:
        return Verdict(NOT_A_PAIR)
    last_at = max(fill.at for fill in fills)
    last = {fill.order_id for fill in fills if fill.at == last_at}
    if len(last) != 1:
        return Verdict(NOT_A_PAIR)  # two orders filled in one second: which closed it?
    closing = by_id[last.pop()]
    if listed is not None and closing.product not in listed:
        return Verdict(UNCHECKED)  # no row of it: what was held cannot be told from the fills
    left = [
        order
        for order in orders
        if order.id != closing.id
        and order.side == closing.side
        and order.kind != MARKET
        and order.state in (WORKING, CHANGING)
        and order.quantity > order.filled
    ]
    path = _held_over_the_day([fill for fill in fills if fill.product == closing.product])
    if path[-2][1] * _sign(closing.side) >= 0:
        return Verdict(NOT_A_PAIR, closing.id)  # the last fill closed nothing on its side
    whole = _whole_reason(exchange, closing, last_at, now)
    if whole:
        return Verdict(NOT_A_PAIR, closing.id, left={order.id: whole for order in left})
    cancel, kept = [], {}
    for order in left:
        why = _reason(order, closing, orders, fills, path, last_at)
        if why:
            kept[order.id] = why
        else:
            cancel.append(order.id)
    return Verdict(READY, closing.id, tuple(cancel), kept)


def _adds_up(by_id: Mapping[str, Order], fills: list[Fill]) -> bool:
    """Whether the trades are exactly the orders' fills. A trade the order book does not list
    yet, or a fill the trade book does not, says the two were read apart: neither tells alone."""
    filled: dict[str, int] = {}
    for fill in fills:
        order = by_id.get(fill.order_id)
        if order is None or fill.quantity <= 0:
            return False
        if (fill.side, fill.product) != (order.side, order.product):
            return False
        filled[fill.order_id] = filled.get(fill.order_id, 0) + fill.quantity
    return all(order.filled == filled.get(order.id, 0) for order in by_id.values())


def _held_over_the_day(fills: list[Fill]) -> list[tuple[float, int]]:
    """What was held in one product, as (from when, quantity): first what the day began with
    (nothing is held now, so it follows from the day's fills), then after each moment something
    filled. Trades of one second are one moment: which came first cannot be told."""
    held = -sum(_sign(fill.side) * fill.quantity for fill in fills)
    path = [(float("-inf"), held)]
    for fill in sorted(fills, key=lambda each: each.at):
        held += _sign(fill.side) * fill.quantity
        if path[-1][0] == fill.at:
            path[-1] = (fill.at, held)
        else:
            path.append((fill.at, held))
    return path


def _whole_reason(exchange: str, closing: Order, last_at: float, now: float) -> str:
    """Why nothing of the instrument is cancelled, or "" when each order may be judged."""
    if exchange.upper() in CASH_EXCHANGES and closing.product == "CNC":
        return DELIVERY
    if closing.state not in (COMPLETE, CANCELLED):
        return MOVING  # the rest of it still works, so it may still fill
    if closing.source == OTHER:
        return CLOSED_BY_OTHER
    if closing.source not in (*HIS_OWN, WATCH):
        return CLOSED_BY_UNKNOWN  # the kill switch's exit, for one: no record names its orders
    if closing.kind == MARKET and closing.source != WATCH:
        return BY_HAND
    if now - last_at > FRESH_S:
        return STALE
    return ""


def _reason(
    order: Order,
    closing: Order,
    orders: list[Order],
    fills: list[Fill],
    path: list[tuple[float, int]],
    last_at: float,
) -> str:
    """Why ``order`` is not cancelled, or "" when it may be."""
    if order.product != closing.product:
        return OTHER_PRODUCT
    if order.linked:
        return LINKED
    if order.source == OTHER:
        return NOT_HIS
    if order.source not in HIS_OWN or order.placed_at is None:
        return NOT_KNOWN
    if order.placed_at >= last_at:
        return LATER
    if order.changed_at is not None and order.changed_at > last_at:
        return CHANGED
    if order.state != WORKING:
        return MOVING
    most = _most_held(order.placed_at, path, -_sign(closing.side))
    if most == 0:
        return EARLIER
    if _beside(order, orders, fills, last_at) > most:
        return MORE
    return ""


def _most_held(placed_at: float, path: list[tuple[float, int]], way: int) -> int:
    """The most that was held from ``placed_at`` until the closing fill, ``way`` +1 for a long and
    -1 for a short; 0 when the position was not open, that way, all that time."""
    then = [held for since, held in path if since <= placed_at][-1]
    after = [held for since, held in path[:-1] if since > placed_at]
    held = [each * way for each in (then, *after)]
    return max(held) if min(held) > 0 else 0


def _beside(order: Order, orders: list[Order], fills: list[Fill], last_at: float) -> int:
    """The quantity of every order of ``order``'s kind, side and product that worked beside it
    before the close, itself and the closing order included: the whole of one that works or
    filled, what filled of one that was cancelled."""
    last_fill: dict[str, float] = {}
    for fill in fills:
        last_fill[fill.order_id] = max(fill.at, last_fill.get(fill.order_id, fill.at))
    total = 0
    for each in orders:
        if (each.side, each.product, each.kind) != (order.side, order.product, order.kind):
            continue
        if each.state == REJECTED or (each.placed_at is not None and each.placed_at >= last_at):
            continue
        if each.state == COMPLETE and last_fill.get(each.id, last_at) < order.placed_at:
            continue  # it had filled before this one was placed
        if each.state == CANCELLED and (each.changed_at or last_at) < order.placed_at:
            continue  # it had ended before this one was placed
        total += each.filled if each.state == CANCELLED else each.quantity
    return total
