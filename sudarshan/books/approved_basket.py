"""A basket of the app's own that waited for approval and closes something (M6.9, E24, v0.30.0).

In Semi-Auto a basket placed on the app's own pages (the Strategy Builder's, the Arbitrage page's) waits in
the Action Center like any order. Some of its orders can close what is held. Approved after that position
was closed another way, they opened one the other way round, as a single order did before ``compared.py``.

- **As it is kept** the server compares each of its orders with what is held in the book it is for, and
  notes the ones that only close (``closing_legs``, ``kept.CLOSING_LEGS``).
- **As it is approved** those are compared again, all of them, under the claim every exit takes
  (``exit_guard``), with both books read under it. Each has to close what is held as it did then. If one
  does not, or it cannot be told, or an exit of it is on its way, nothing of the basket is sent: it waits on,
  and the words name the contract. A basket goes whole or not at all: made smaller, a spread is another trade.
- **After it** an order of it that closed at market leaves the hold that any exit leaves, until Upstox's
  order book shows it ended.

A basket with nothing that closes is an entry, and goes as it was placed. So does one whose books could not
be read as it was kept: nobody can say later which of its orders was meant to close. A basket, an options order
or a multi-leg one that comes from an outside program or from Flow is kept byte for byte as it came, and
nothing is read for it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any

from sudarshan.books import compared, exit_guard, expected_mode, kept, surface_exits
from sudarshan.books.surface_exits import Answer, Book
from utils.logging import get_logger

logger = get_logger(__name__)

#: ``(position, side) -> Book``.
Reader = Callable[[exit_guard.Position, str], Book]

_WAITS_ON = "Nothing was sent, and this basket still waits here."
_THEN = "Reject it, or place a new one for what you hold."
#: What is in the way of an order that would close: ``{0}`` its contract, ``{1}`` its product, ``{2}`` its
#: words ("sell 65"), ``{3}`` how much is held, ``{4}`` the side it would open.
_GONE = "{0} is no longer held as {1}, so {2} would open a {4} position. " + _THEN
_LESS = "You hold only {3} of {0} as {1} now, and this basket would {2}. " + _THEN
_OTHER_WAY = "{0} is held the other way as {1} now, so {2} would add to it. " + _THEN
_NOT_KNOWN = "How much you hold in {0} could not be read just now. Approve it again in a moment."
_ON_ITS_WAY = (
    "An exit of {0} is on its way, or has not ended yet. Look at Orders, then approve it again."
)


@dataclass(frozen=True)
class Leg:
    """What a basket asks for of one position on one side: all of its orders there together."""

    position: exit_guard.Position
    side: str
    quantity: int
    rests: bool  # every one of them waits at its price once it is placed

    @property
    def words(self) -> str:
        return f"{self.side.lower()} {self.quantity}"


def _legs(orders: Iterable[dict[str, Any]]) -> list[Leg]:
    """The orders of a basket by position and side."""
    found: dict[tuple[exit_guard.Position, str], Leg] = {}
    for order in orders:
        where = compared.of(order), str(order.get("action") or "").strip().upper()
        before = found.get(where)
        quantity = int(float(order.get("quantity") or 0)) + (before.quantity if before else 0)
        rests = kept.rests(order) and (before is None or before.rests)
        found[where] = Leg(*where, quantity, rests)
    return list(found.values())


def _reader(sandbox: bool, api_key: str, auth_token: str | None, broker: str | None) -> Reader:
    if sandbox:
        return lambda position, side: compared.sandbox_book(api_key, position, side)
    read = surface_exits.book_reader(api_key, auth_token, broker)
    return lambda position, side: read(*position, side)


def _held(leg: Leg, book: Book, sandbox: bool) -> int | None:
    """What is held where ``leg`` trades, signed; None when that cannot be told."""
    if not book.sized or not book.positions_read:
        return None
    if not sandbox and compared.SENT.unlisted(leg.position[1], book.statuses):
        return None
    held = compared.held_of(leg.position, leg.side, book)
    return 0 if held is None and book.closed_out else held


def closing_legs(api_key: str, basket: dict[str, Any], sandbox: bool) -> tuple[int, ...]:
    """The numbers of the orders of ``basket``, from 0, that only close what is held now, as it is kept
    for approval; empty for an entry, and when the books cannot say. Each read is cut off after a few
    seconds: the page waits for the answer."""
    from sudarshan.guard import readers

    orders = basket.get("orders") or []
    read, closes = _reader(sandbox, api_key, None, None), set()
    try:
        for leg in _legs(orders):
            if compared.never_closes(leg.position, leg.side):
                continue
            with readers.limited():
                held = _held(leg, read(leg.position, leg.side), sandbox)
            if (
                held is not None
                and compared.effect(leg.side, leg.quantity, held) == compared.CLOSES
            ):
                closes.add((leg.position, leg.side))
        return tuple(
            number
            for number, order in enumerate(orders)
            if (compared.of(order), str(order.get("action") or "").strip().upper()) in closes
        )
    except Exception:
        logger.exception("What is held could not be read for a basket that waits for approval")
        return ()


def send(
    basket: dict[str, Any], numbers: Iterable[int], api_key: str, auth_token: str, broker: str
) -> Answer:
    """Send an approved basket whose orders ``numbers`` closed something when it was kept, if each of
    them still does; else nothing, and it waits on.

    Returns:
        The basket service's own answer; or a refusal (424, ``nothing_sent``) with ``kept.STILL_WAITS``.
    """
    from database.settings_db import get_analyze_mode

    sandbox = bool(get_analyze_mode())
    switched = expected_mode.refusal(sandbox)
    if switched:  # before any book is read; the service asks again on the read that picks its pipe
        return switched
    orders = basket.get("orders") or []
    legs = _legs(orders[number] for number in numbers if number < len(orders))
    book = "sandbox" if sandbox else "live"
    # The books read below and the pipe the basket takes are one.
    mode = expected_mode.ANALYZE if sandbox else expected_mode.LIVE
    with expected_mode.expecting(mode), ExitStack() as claims:
        for leg in {each.position: each for each in legs}.values():  # one claim a position
            if claims.enter_context(exit_guard.EXITS.one(book, leg.position, rests=leg.rests)):
                return _waits(leg, _ON_ITS_WAY)
        read = _reader(sandbox, api_key, auth_token, broker)
        for leg in legs:
            in_the_way = _in_the_way(leg, read, book)
            if in_the_way:
                return in_the_way
        return _placed(basket, legs, book, api_key, auth_token, broker)


def _in_the_way(leg: Leg, read: Reader, book: str) -> Answer | None:
    """Why ``leg`` may not go now, from the books read under its claim; None when it still closes."""
    from sudarshan.guard import readers

    try:
        with readers.limited():
            found = read(leg.position, leg.side)
    except Exception:
        logger.exception("Upstox's books could not be read for an approved basket")
        return _waits(leg, _NOT_KNOWN)
    if leg.position in exit_guard.EXITS.placed_lately(book) and exit_guard.EXITS.hold_verdict(
        book, leg.position, found.statuses
    ):
        return _waits(leg, _ON_ITS_WAY)
    held = _held(leg, found, book == "sandbox")
    if held is None:
        return _waits(leg, _NOT_KNOWN)
    if found.working:
        return _waits(leg, _ON_ITS_WAY)
    if surface_exits.closable(leg.side, held) >= leg.quantity:
        return None
    if surface_exits.closable(leg.side, held):
        return _waits(leg, _LESS, held)
    return _waits(leg, _OTHER_WAY if held else _GONE, held)


def _waits(leg: Leg, why: str, held: int = 0) -> Answer:
    opens = "short" if leg.side == "SELL" else "long"
    said = why.format(
        exit_guard.trader_name(leg.position), leg.position[2], leg.words, abs(held), opens
    )
    logger.warning("Approved basket not sent: %s", said)
    body = {"status": "error", "message": said, "nothing_sent": True, surface_exits.HELD: True}
    # Not 409: the approve routes read that as "another request is sending this very order".
    return False, {**body, kept.STILL_WAITS: f"{_WAITS_ON} {said}"}, 424


def _placed(
    basket: dict[str, Any], legs: list[Leg], book: str, api_key: str, auth_token: str, broker: str
) -> Answer:
    """Hand the basket to OpenAlgo's own service, and note the hold that an exit leaves for what of it
    closed at market in Live."""
    from services.basket_order_service import place_basket_order

    answer = None
    try:
        answer = place_basket_order(
            basket_data=basket, api_key=api_key, auth_token=auth_token, broker=broker
        )
        return answer
    finally:
        if book == "live" and not (answer and surface_exits.refused(answer)):
            for leg in legs:
                if not leg.rests and (ids := _orders_of(leg, answer)) is not None:
                    exit_guard.EXITS.placed(book, leg.position, ids, leg.side)


def _orders_of(leg: Leg, answer: Answer | None) -> tuple[str, ...] | None:
    """The orders Upstox named for ``leg``; empty when the answer of one of them was lost, so it may
    have gone; None when none of it went. The basket's rows say no more of one that did not go."""
    from utils.httpx_client import UNANSWERED_ORDER_MESSAGE

    body = answer[1] if answer and isinstance(answer[1], dict) else {}
    rows = body.get("results")
    if not isinstance(rows, list):
        return ()
    mine = [row for row in rows if isinstance(row, dict) and row.get("symbol") == leg.position[1]]
    if any(row.get("message") == UNANSWERED_ORDER_MESSAGE for row in mine) or not mine:
        return ()
    ids = tuple(str(row["orderid"]) for row in mine if row.get("orderid"))
    return ids or None
