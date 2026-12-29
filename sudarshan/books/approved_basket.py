"""A basket of the app's own that waited for approval and closes something (M6.9, E24, v0.30.0).

In Semi-Auto a basket placed on the app's own pages (the Strategy Builder's, the Arbitrage page's) waits in
the Action Center like any order. Some of its orders can close what is held. Approved after that position
was closed another way, they opened one the other way round, as a single order did before ``compared.py``.

- **As it is kept** the server compares each of its orders with what is held in the book it is for, and
  notes the ones that only close (``closing_legs``, ``kept.CLOSING_LEGS``). When that cannot be read it is
  not kept, and he is asked to place it again: nobody can say later which of its orders was meant to close.
- **As it is approved** those are compared again, all of them, under the claim every exit takes
  (``exit_guard``). Each has to close what is held as it did then. If one does not, or it cannot be told, or
  an exit of it is on its way, nothing of the basket is sent: it waits on, and the words name the contract.
  A basket goes whole or not at all: made smaller, a spread is another trade.
- **After it** an order of it that closed at market leaves the hold that any exit leaves, until Upstox's
  order book shows it ended.

Both of Upstox's books are read once each time, whatever the number of its orders, each read cut off after a
few seconds: the page waits for the answer, and his own Exit of a position it closes waits for the claim.

A basket with nothing that closes is an entry, and goes as it was placed. A basket, an options order or a
multi-leg one that comes from an outside program or from Flow is kept byte for byte as it came, and nothing
is read for it. Nor are the books of a broker other than Upstox: such a basket is an entry here.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Any

from sudarshan.books import compared, exit_guard, expected_mode, kept, surface_exits
from sudarshan.books.surface_exits import Answer, Book
from utils.logging import get_logger

logger = get_logger(__name__)

_NOT_KEPT = (
    "What you hold could not be read just now, so the app cannot tell which of these orders close a "
    "position. Nothing was sent, and nothing waits for your approval. Place the basket again in a moment."
)
_WAITS_ON = "Nothing was sent, and this basket still waits here."
_THEN = "Reject it, or place a new one for what you hold."
#: What is in the way of an order that would close: ``{0}`` its contract, ``{1}`` its product, ``{2}`` its
#: words ("sell 65"), ``{3}`` how much is held, ``{4}`` the side it would open. An exit of its position that
#: is on its way is said in the guard's own words.
_GONE = "{0} is no longer held as {1}, so {2} would open a {4} position. " + _THEN
_LESS = "You hold only {3} of {0} as {1} now, and this basket would {2}. " + _THEN
_OTHER_WAY = "{0} is held the other way as {1} now, so {2} would add to it. " + _THEN
_WOULD = {compared.OPENS: _GONE, compared.TURNS: _LESS, compared.ADDS: _OTHER_WAY}
_NOT_KNOWN = "How much you hold in {0} could not be read just now. Approve it again in a moment."


@dataclass(frozen=True)
class Leg:
    """What a basket asks for of one position on one side: all of its orders there together."""

    position: exit_guard.Position
    side: str
    quantity: int
    rests: bool  # every one of them waits at its price once it is placed
    at_once: bool  # every one of them goes at market

    @property
    def words(self) -> str:
        return f"{self.side.lower()} {self.quantity}"


def _where(order: dict[str, Any]) -> tuple[exit_guard.Position, str]:
    return compared.of(order), str(order.get("action") or "").strip().upper()


def _legs(orders: Iterable[dict[str, Any]]) -> list[Leg]:
    """The orders of a basket by position and side."""
    found: dict[tuple[exit_guard.Position, str], Leg] = {}
    for order in orders:
        where, rests = _where(order), kept.rests(order)
        before = found.get(where) or Leg(*where, 0, True, True)
        quantity = before.quantity + int(float(order.get("quantity") or 0))
        found[where] = Leg(*where, quantity, before.rests and rests, before.at_once and not rests)
    return list(found.values())


def _reader(
    sandbox: bool, api_key: str, auth_token: str | None = None, broker: str | None = None
) -> Callable[[Sequence[Leg]], list[Book]]:
    """What the book of the basket's mode says for each of its legs, cut off after a few seconds."""
    from sudarshan.guard import readers

    def read(legs: Sequence[Leg]) -> list[Book]:
        if sandbox:
            return [compared.sandbox_book(api_key, leg.position, leg.side) for leg in legs]
        with readers.limited():
            asked = [(*leg.position, leg.side) for leg in legs]
            return surface_exits.books_reader(api_key, auth_token, broker)(asked)

    return read


def _held(leg: Leg, book: Book, sandbox: bool) -> int | None:
    """What is held where ``leg`` trades, signed; None when that cannot be told."""
    if not book.sized or not book.positions_read:
        return None
    if not sandbox and compared.SENT.unlisted(leg.position[1], book.statuses):
        return None
    held = compared.held_of(leg.position, leg.side, book)
    return 0 if held is None and book.closed_out else held


def closing_legs(
    api_key: str, basket: dict[str, Any], sandbox: bool
) -> tuple[tuple[int, ...], Answer | None]:
    """What to keep with a basket that has to wait for approval.

    Returns:
        The numbers of its orders, from 0, that only close what is held now, and None; empty for an
        entry. Or, when the books cannot say, the refusal to keep it.
    """
    orders = basket.get("orders") or []
    try:
        legs = [leg for leg in _legs(orders) if not compared.never_closes(leg.position, leg.side)]
        books = _reader(sandbox, api_key)(legs) if legs else []
    except Exception:
        logger.exception("What is held could not be read for a basket that waits for approval")
        return (), _not_kept()
    closes = set()
    for leg, book in zip(legs, books, strict=True):
        if not book.sized:
            continue  # another broker's books are not read here
        held = _held(leg, book, sandbox)
        if held is None:
            return (), _not_kept()
        if compared.effect(leg.side, leg.quantity, held) == compared.CLOSES:
            closes.add((leg.position, leg.side))
    return tuple(n for n, order in enumerate(orders) if _where(order) in closes), None


def _not_kept() -> Answer:
    return False, {"status": "error", "message": _NOT_KEPT, "nothing_sent": True}, 424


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
    if switched:
        # Before any book is read. The basket's own service asks again, on the read that picks its pipe, so
        # what is read here and where the basket goes are one book's.
        return switched
    orders = basket.get("orders") or []
    legs = _legs(orders[number] for number in numbers if number < len(orders))
    book = "sandbox" if sandbox else "live"
    with ExitStack() as claims:
        for leg in {each.position: each for each in legs}.values():  # one claim a position
            claim = exit_guard.EXITS.one(book, leg.position, order=True, rests=leg.rests)
            busy = claims.enter_context(claim)
            if busy:
                return _waits(surface_exits.BUSY, busy)
        try:
            books = _reader(sandbox, api_key, auth_token, broker)(legs)
        except Exception:
            logger.exception("What is held could not be read for an approved basket")
            books = [Book(positions_read=False)] * len(legs)
        for leg, found in zip(legs, books, strict=True):
            in_the_way = _in_the_way(leg, found, book)
            if in_the_way:
                return _waits(*in_the_way)
        return _placed(basket, legs, book, api_key, auth_token, broker)


def closed_nothing(answer: Answer) -> bool:
    """Whether an approved basket is known to have closed nothing, and nothing else to be closing what it is
    for: it sent nothing because less is held, or none (``kept.Press``). False for any other answer."""
    body = answer[1] if isinstance(answer[1], dict) else {}
    return body.get("nothing_sent") is True and body.get("why") in (compared.OPENS, compared.TURNS)


def _in_the_way(leg: Leg, found: Book, book: str) -> tuple[str, str] | None:
    """Why ``leg`` may not go now, from the books read under its claim, as one word and as he reads it;
    None when it still closes."""
    said = exit_guard.EXITS.hold_verdict(book, leg.position, found.statuses, order=True)
    if said:
        return surface_exits.EARLIER, said
    held = _held(leg, found, book == "sandbox")
    if held is None:
        return surface_exits.UNCONFIRMED, _said(_NOT_KNOWN, leg)
    if found.working:
        working = list(found.working)
        return surface_exits.WORKING, exit_guard.market_exit_working(
            leg.position, working, order=True
        )
    does = compared.effect(leg.side, leg.quantity, held)
    return None if does == compared.CLOSES else (does, _said(_WOULD[does], leg, held))


def _said(why: str, leg: Leg, held: int = 0) -> str:
    opens = "short" if leg.side == "SELL" else "long"
    name = exit_guard.trader_name(leg.position)
    return why.format(name, leg.position[2], leg.words, abs(held), opens)


def _waits(why: str, said: str) -> Answer:
    logger.warning("Approved basket not sent: %s", said)
    # Not 409: the approve routes read that as "another request is sending this very order".
    _ok, body, status = surface_exits.held_answer(said, 424, why)
    return False, {**body, kept.STILL_WAITS: f"{_WAITS_ON} {said}"}, status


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
    """The orders Upstox named for ``leg``, all of them market orders; None when none of it went.

    Empty when they cannot be told: the answer of one was lost, so it may have gone, or came without its
    number; or an order of it rests at its price, and the basket's rows do not say which. The order book is
    then asked for a market order that works on this side of the position.
    """
    from utils.httpx_client import UNANSWERED_ORDER_MESSAGE

    body = answer[1] if answer and isinstance(answer[1], dict) else {}
    rows = body.get("results")
    if not isinstance(rows, list):
        return ()
    mine = [row for row in rows if isinstance(row, dict) and row.get("symbol") == leg.position[1]]
    went = [row for row in mine if row.get("status") == "success"]
    lost = any(row.get("message") == UNANSWERED_ORDER_MESSAGE for row in mine) or not mine
    if lost or (went and not leg.at_once) or not all(row.get("orderid") for row in went):
        return ()
    return tuple(str(row["orderid"]) for row in went) or None
