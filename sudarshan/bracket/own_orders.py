"""The owner's own resting closing orders, cancelled before the server's exit goes (M5.20).

The set-up the README recommends is a stop order resting at Upstox with the server keeping the
target and the trail. When the server's level is reached, that stop still rests: Upstox may
refuse the server's exit beside it (it can count the second sell as a new short), or take it and
leave the stop behind, where it would open a short at its trigger. So, under the same claim that
covers the exit and before the exit is sent, ``sender`` cancels those orders one by one through
the app's own cancel and reads the books once more; this module says **which** orders, and keeps
each one to one cancel at a time with the cancel of an order left behind
(``sudarshan.books.leftover_cancel``), which may look at the same order at the same moment.

An order is cancelled only when all of this holds (``his_to_cancel``, pure):

- it rests at the exchange (open, or waiting for its trigger), a stop or a limit, not at market;
- it is on the side that closes the watched position, in the position's product;
- what is left of it is no more than is held;
- the owner placed it himself, on one of the app's own screens or in Upstox's app, as
  ``leftover_books`` reads OpenAlgo's records: never a strategy's, an alert's or a script's, never
  one whose sender cannot be told, never a leg of a GTT or a cover order (Upstox ends those).

Nothing here sends or reads anything.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from typing import Any

from sudarshan.books import leftover_books, leftover_cancel
from sudarshan.books import leftover_rule as rule
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: A cancel the leftover rule claimed this long ago is over, however it went: one Upstox call
#: takes 120 s at most. After it the server may send its own for an order that still rests.
LEFTOVER_DONE_S = 150.0
KEPT_S = 24 * 3600.0
MAX_KEPT = 2000


def his_to_cancel(
    orders: Iterable[rule.Order], product: str, side: str, held: int
) -> list[rule.Order]:
    """Of one contract's orders, those the server may cancel before it closes ``held`` (a count,
    never signed) in ``product`` with an order on ``side``. Pure."""
    return [
        order
        for order in orders
        if order.state == rule.WORKING
        and order.kind in (rule.STOP, rule.LIMIT)
        and order.side == side
        and order.product == product
        and order.source in rule.HIS_OWN
        and not order.linked
        and 0 < order.quantity - order.filled <= held
    ]


def live_his(
    upstox: Any, auth: str, exchange: str, rows: list[dict], product: str, side: str, held: int
) -> set[str]:
    """The ids, among Upstox's order rows ``rows`` of one contract, of the orders
    ``his_to_cancel`` allows. Who placed each is read from OpenAlgo's own records (and, for one
    placed in Upstox's app, Upstox's GTT book); when that cannot be read, none is his."""
    by_id = {str(row.get("order_id") or "").strip(): row for row in rows}
    try:
        books = leftover_books.Books(
            held=None,
            orders=[leftover_books._live_order(upstox, exchange, row) for row in rows],
            fills=[],
            rows=by_id,
        )
        books = leftover_books.with_sources(books, set(by_id), auth)
    except leftover_books.Unreadable as exc:
        logger.warning(f"The owner's own orders beside a server watch exit were not judged: {exc}")
        return set()
    return {order.id for order in his_to_cancel(books.orders, product, side, held)}


class _Ours:
    """The cancels this module claimed, so that it may try its own again. Dict work only under a
    real lock: the app's requests come on green threads or on real ones."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._taken: dict[tuple[str, str], float] = {}

    def add(self, key: tuple[str, str]) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._taken) >= MAX_KEPT:
                self._taken = {k: at for k, at in self._taken.items() if now - at < KEPT_S}
            if len(self._taken) < MAX_KEPT:
                self._taken[key] = now

    def has(self, key: tuple[str, str]) -> bool:
        with self._lock:
            return key in self._taken


OURS = _Ours()


def may_cancel(book: str, order_id: str) -> bool:
    """Whether the server may send a cancel for this order now. One claim covers it and the
    leftover rule (``leftover_cancel.CLAIMS``), taken and checked in one hold there: while the
    leftover rule's own cancel of the order may still be on its way, a second is never sent
    beside it. The server may repeat its own cancel (one that was refused, or got no answer)."""
    key = (book, order_id)
    if leftover_cancel.CLAIMS.take(book, order_id):
        OURS.add(key)
        return True
    if OURS.has(key):
        return True
    age = leftover_cancel.CLAIMS.age(book, order_id)
    return age is not None and age > LEFTOVER_DONE_S
