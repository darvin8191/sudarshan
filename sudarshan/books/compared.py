"""What an order of the app's own does to what is held, worked out by the server (M6.9, v0.29.0).

In Semi-Auto an order that closes part or all of a position waited as a plain order at its own size:
Exit part, a stop, a target, a Sell typed in the ticket, the chart's Close half. Approved after the
position was closed another way, it opened one the other way round. No page can say reliably what an
order does, so the server looks when one has to wait (``at_the_door``): it reads what is held in the
book the order is for, Upstox's or the sandbox's, and compares (``effect``).

- It only closes or reduces: kept as that (``kept.CLOSES``), and sized when it is approved.
- It opens, adds, or would turn the position: a plain order, kept and approved as before.
- What is held could not be read: kept as not compared (``kept.UNREAD``). The approval reads the
  books, and sends it only if it closes what is held then (``approved.close``).

A basket is looked at order by order the same way (``approved_basket``).

Asked only for a single order (``kept.SINGLE``) or a basket of a request that named its mode, which only
the app's own pages do: an alert's or a script's order is kept byte for byte as it was, and nothing is read for
it. Each read is cut off after a few seconds (``guard.readers.limited``), so a page is never left
waiting on a slow Upstox. This is a note, never a permission: whatever it says, the approval of an
order that closes reads the books again, under the claim every exit takes.

**Shares held for delivery.** A sale from Holdings shows in the positions as a minus quantity, and is
no position. So for NSE and BSE in CNC only what was bought today counts here, a Buy closes nothing,
and a Sell of a holding stays a plain order: a delivery sell with no shares behind it is refused by
Upstox and by the sandbox, so it can open nothing. A Protect waits as a close whatever is held; its
approval looks at the holding (``shares_book``).

**An order approved a moment ago** can be missing from Upstox's order book for a moment (``SENT``). What is
held is not known until the book lists it: an order compared or sized then would count it twice.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from sudarshan.books import exit_guard, expected_mode, fills, kept, protect_check, surface_exits
from sudarshan.books.surface_exits import Book
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: What an order does to what is held.
CLOSES, OPENS, ADDS, TURNS = "closes", "opens", "adds", "turns"


class _Sent:
    """The orders approvals sent to Upstox a moment ago, by contract, until its order book lists them;
    one whose answer named none, as long as such an exit counts as placed just now
    (``exit_guard.EXIT_SHOWS_WITHIN_S``). Kept under a real lock held for dict work only: two
    approvals can run on two threads."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._ids: dict[str, dict[str, float]] = {}

    def note(self, symbol: object, order_id: object = None) -> None:
        """``order_id``: None when the answer named none and the order may have gone."""
        now = time.monotonic()
        with self._lock:
            for each in list(self._ids):
                self._forget_old(each, now)
            self._ids.setdefault(str(symbol).upper(), {})[str(order_id or "")] = now

    def unlisted(self, symbol: object, statuses: dict[str, str] | None) -> bool:
        """Whether ``statuses`` (Upstox's order book) misses one of them. One it lists is forgotten;
        a book that was not read (None) says nothing, and is refused on its own account."""
        if statuses is None:
            return False
        name = str(symbol).upper()
        with self._lock:
            self._forget_old(name, time.monotonic())
            for order_id in list(self._ids.get(name, {})):
                if order_id in statuses:
                    del self._ids[name][order_id]
            return bool(self._ids.get(name))

    def _forget_old(self, name: str, now: float) -> None:
        """Drop what is older than an order may stay unlisted, and an empty name; under the lock."""
        ids = self._ids.get(name, {})
        named, unnamed = exit_guard.EXIT_HOLD_UNCONFIRMED_S, exit_guard.EXIT_SHOWS_WITHIN_S
        for order_id, at in list(ids.items()):
            if now - at > (named if order_id else unnamed):
                del ids[order_id]
        if not ids:
            self._ids.pop(name, None)


SENT = _Sent()


def for_delivery(position: exit_guard.Position) -> bool:
    """Whether ``position`` is of shares held for delivery (NSE or BSE, CNC)."""
    return position[0] in fills.CASH_EXCHANGES and position[2] == "CNC"


def held_of(position: exit_guard.Position, side: object, book: Book) -> int | None:
    """What ``book`` says is held for an order on ``side``, signed; None when it cannot say."""
    a_sale_from_holdings = for_delivery(position) and str(side or "").strip().upper() == "SELL"
    if book.held is None or not a_sale_from_holdings:
        return book.held
    return max(book.held, 0)


def never_closes(position: exit_guard.Position, side: object) -> bool:
    """Whether an order on ``side`` closes nothing whatever is held: a Buy of shares for delivery."""
    return for_delivery(position) and str(side or "").strip().upper() == "BUY"


def effect(side: object, quantity: int, held: int) -> str:
    """What an order for ``quantity`` on ``side`` does to ``held`` (signed)."""
    covered = surface_exits.closable(side, held)
    if covered:
        return CLOSES if covered >= quantity else TURNS
    return ADDS if held else OPENS


def of(order: dict[str, Any]) -> exit_guard.Position:
    """The position a single order is for, as the app writes it."""
    return exit_guard.position_of(
        order.get("exchange"), order.get("symbol"), order.get("product") or "MIS"
    )


def at_the_door(
    api_key: str, order: dict[str, Any], kind: str
) -> tuple[str | tuple[int, ...] | None, expected_mode.Answer | None]:
    """What to keep with an order that has to wait for approval, as ``kept.noted`` takes it.

    Returns:
        ``(what it does, None)``; the first is None for an order nobody compares, and for a basket the
        numbers of its orders that only close (``approved_basket``). Or the second is why it is not kept
        waiting: the app was switched while the books were read, or a basket could not be compared.
    """
    if expected_mode.decided_in() is None or kept.is_a_close():
        return None, None
    if kind == kept.GTT:
        return (kept.CLOSES if protect_check.is_protect(order) else None), None
    if kind == kept.BASKET:
        from sudarshan.books import approved_basket  # it reads this module

        sandbox = expected_mode.decided_in() == expected_mode.ANALYZE
        legs, unread = approved_basket.closing_legs(api_key, order, sandbox)
        return legs, expected_mode.refused_now() or unread
    if kind not in kept.SINGLE:
        return None, None
    does = _looked_at(api_key, order)
    return does, expected_mode.refused_now()


def _looked_at(api_key: str, order: dict[str, Any]) -> str:
    position, side = of(order), str(order.get("action") or "").strip().upper()
    if never_closes(position, side):
        return kept.OPENS
    try:
        from sudarshan.guard import readers

        quantity = int(order["quantity"])
        with readers.limited():
            if expected_mode.decided_in() == expected_mode.ANALYZE:
                book = sandbox_book(api_key, position, side)
            else:
                book = surface_exits.book_reader(api_key)(*position, side)
    except Exception:
        logger.exception("What is held could not be read for an order that waits for approval")
        return kept.UNREAD
    if not book.sized or book.closed_out:
        return kept.OPENS  # another broker's books are not read here; or flat (Book.closed_out)
    held = held_of(position, side, book)
    if held is None or not book.positions_read or SENT.unlisted(position[1], book.statuses):
        return kept.UNREAD
    return kept.CLOSES if effect(side, quantity, held) == CLOSES else kept.OPENS


def sandbox_book(api_key: str, position: exit_guard.Position, side: object) -> Book:
    """What the sandbox holds of ``position``, and its market orders still open on ``side``: one with
    no price yet waits for it."""
    from services import sandbox_service

    try:
        ok, body, _status = sandbox_service.sandbox_get_positions(api_key, {})
        orders_ok, orders, _status = sandbox_service.sandbox_get_orderbook(api_key, {})
        if not (ok and orders_ok):
            return Book(positions_read=False)
        ours = lambda row: (  # noqa: E731 - one test for both lists
            exit_guard.position_of(row.get("exchange"), row.get("symbol"), row.get("product"))
            == position
        )
        held = sum(int(float(row.get("quantity") or 0)) for row in body["data"] if ours(row))
        working = tuple(
            exit_guard.WorkingOrder(str(row["action"]).upper(), int(row.get("quantity") or 0))
            for row in orders["data"]["orders"]
            if ours(row)
            and str(row.get("action")).upper() == str(side).upper()
            and str(row.get("pricetype")).upper() == "MARKET"
            and str(row.get("order_status")).lower() not in exit_guard.FINAL_STATUSES
        )
    except Exception:
        logger.exception("The sandbox's books could not be read to size an approved close")
        return Book(positions_read=False)
    return Book(held=held, working=working)


def shares_book(
    book: Book, sandbox: bool, api_key: str, auth_token: str, broker: str, position: tuple
) -> Book:
    """``book``, read a moment ago for a share in CNC, with the shares in Holdings counted in: what a
    Protect may sell. Today's sales from Holdings are the position's minus quantity, and Holdings may
    count them until the next day, as the sandbox's do, so the two are added up."""
    from services import holdings_service, sandbox_service

    if book.held is None or not book.positions_read:
        return book
    try:
        if sandbox:
            ok, body, _status = sandbox_service.sandbox_get_holdings(api_key, {})
        else:
            ok, body, _status = holdings_service.get_holdings(auth_token=auth_token, broker=broker)
        if not ok:
            return Book(positions_read=False)
        exchange, symbol, _product = position
        shares = sum(
            int(float(row.get("quantity") or 0))
            for row in body["data"]["holdings"]
            if exit_guard.position_of(row.get("exchange"), row.get("symbol"), "")[:2]
            == (exchange, symbol)
        )
    except Exception:
        logger.exception("The holdings could not be read to size an approved Protect")
        return Book(positions_read=False)
    return replace(book, held=max(0, shares + book.held))
