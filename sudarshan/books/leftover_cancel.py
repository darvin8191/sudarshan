"""One order left working when its position closed, cancelled by itself (M5.20, N10.4).

``sudarshan-alerts`` hears a fill first and asks here, through the sealed route of
``blueprints/sudarshan_books.py``: "this contract's position has closed; these orders still
work". Nothing it says is taken on trust. This module

1. checks the setting (``SUDARSHAN_LEFTOVER_CANCEL``) for the book asked about, that the app is in
   that book's mode, that Upstox is logged in, and that Semi-Auto mode was read and is off
   (``approval``, asked again right before a Live cancel);
2. reads the contract's books itself, fresh (``leftover_books``), and asks the rule
   (``leftover_rule``) which orders may be cancelled;
3. claims each such order under a lock that also checks it was never claimed: one order is
   cancelled by itself once, whoever asks again and however it went;
4. cancels it with the app's own cancel (``services.cancel_order_service``), the one behind the
   Orders page: there is no second way to cancel. The pipe is decided once, here: a Live cancel
   passes ``force_live``, so switching the app to Analyze mode meanwhile cannot send it to the
   sandbox, where it would answer success for an order that still works;
5. says what became of each: cancelled, refused, not confirmed (it may have gone), or filled
   before the cancel came. A cancel that did not go is looked up once in the order book, so the
   owner is told what is true now, not only that it failed.

It never places, changes or closes anything, and nothing here waits on another request, a lock
held across I/O or a timer: it is correct under eventlet, gthread and the development server. The
claims are per process, which is the whole app (gunicorn runs a single worker); the alerts service
keeps its own record of what it asked (``alerts.db``), so a restart of either repeats nothing.
"""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from sudarshan.books import approval, exit_guard, leftover_books, order_flags
from sudarshan.books import leftover_rule as rule
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: The name the cancel carries in OpenAlgo's log.
STRATEGY = "Leftover order"

#: What the answer says of the contract, beside the rule's own states. ``AGAIN`` ones may be
#: asked once more in a minute.
OFF = "off"  # the setting does not cover this book
OTHER_MODE = "other_mode"  # the app is in the other book's mode
NO_LOGIN = "no_login"
SEMI_AUTO = approval.SEMI_AUTO
MODE_UNREAD = approval.UNREAD  # whether his orders wait for his approval could not be read
BUSY = "busy"  # an exit of the position is being placed
AGAIN = frozenset({rule.UNCHECKED, BUSY, MODE_UNREAD})

#: What became of one order.
CANCELLED = "cancelled"
REFUSED = "refused"  # Upstox or the sandbox said no and the order still works
NOT_CONFIRMED = "not_confirmed"
FILLED = "filled"  # it filled before the cancel came
ENDED = "ended"  # it had ended already: cancelled at Upstox, by him or by Upstox
ASKED_BEFORE = "asked_before"  # claimed earlier: nothing is sent a second time
LEFT = "left"  # the rule leaves it, with why

#: A claim is kept this long (an order lives a day at most) and at most this many are.
CLAIM_KEPT_S = 24 * 3600.0
MAX_CLAIMS = 5000
#: A cancel claimed this long ago is over, however it went: one Upstox call takes 120 s at most.
#: After it the other of the two that cancel an order by themselves may send its own.
CANCEL_OVER_S = 150.0
#: Who claimed a cancel: this rule, or the server watch ahead of its exit
#: (``sudarshan/bracket/own_orders.py``). The two share this one claim.
LEFTOVER, WATCH = "leftover", "watch"


class Claims:
    """The orders cancelled by themselves: by this rule, each only ever once; by the server
    watch, which may repeat its own cancel. One claim an order for both, checked and taken in one
    hold of a real lock, which is held for dict work only: while the cancel of one may still be
    on its way (``CANCEL_OVER_S``) the other sends none beside it, and after that it may take the
    claim over, so an order the watch once tried to cancel can still be cancelled as a leftover
    (v0.27.0), and the other way round."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        # (book, order id) -> when it was last claimed, by whom, and whether this rule ever was.
        self._taken: dict[tuple[str, str], tuple[float, str, bool]] = {}

    def take(self, book: str, order_id: str, by: str = LEFTOVER) -> bool:
        """True when ``by`` may send a cancel for the order now, and the claim is then its own.

        The leftover rule: an order nobody claimed, or one the watch claimed more than
        ``CANCEL_OVER_S`` ago; never one it claimed itself before. The watch: an order nobody
        claimed, its own again (the time starts anew), or one the leftover rule claimed more than
        ``CANCEL_OVER_S`` ago.
        """
        now = time.monotonic()
        with self._lock:
            if len(self._taken) >= MAX_CLAIMS:
                self._taken = {
                    key: found
                    for key, found in self._taken.items()
                    if now - found[0] < CLAIM_KEPT_S
                }
            key = (book, order_id)
            found = self._taken.get(key)
            if found is None:
                if len(self._taken) >= MAX_CLAIMS:
                    return False
                tried = False
            else:
                at, owner, tried = found
                if by == LEFTOVER and tried:
                    return False
                if owner != by and now - at <= CANCEL_OVER_S:
                    return False
            self._taken[key] = (now, by, tried or by == LEFTOVER)
            return True

    def age(self, book: str, order_id: str) -> float | None:
        """How long ago the order was last claimed, None when it never was."""
        with self._lock:
            found = self._taken.get((book, order_id))
        return None if found is None else time.monotonic() - found[0]


CLAIMS = Claims()


def _answer(state: str, **more: Any) -> dict[str, Any]:
    return {
        "status": "success",
        "state": state,
        "again": state in AGAIN,
        "closed_by": "",
        "results": [],
        **more,
    }


def _owner() -> tuple[str | None, str | None]:
    """The owner's user name and API key, read inside the process and sent nowhere."""
    from database.auth_db import get_api_key_for_tradingview
    from database.user_db import find_user_by_username

    owner = find_user_by_username()
    if owner is None:
        return None, None
    return owner.username, get_api_key_for_tradingview(owner.username)


def _now() -> float:
    return time.time()


def _in_analyze_mode() -> bool:
    from database.settings_db import get_analyze_mode

    return bool(get_analyze_mode())


def handle(book: str, exchange: str, symbol: str, named: list[str] | None = None) -> dict[str, Any]:
    """Cancel what the rule allows for one contract, and say what became of every order left.

    Args:
        book: "live" or "sandbox".
        exchange, symbol: The contract, as the app writes it.
        named: The orders the caller sees left working; only these are cancelled or named. None:
            every one the rule finds.

    Returns:
        ``{"status": "success", "state", "again", "closed_by", "results"}``: ``closed_by`` is
        "stop", "target" or "watch" (the server's watch on the position), and each result is an
        order's ``outcome`` with what it was and, for one left, ``why``.
    """
    if not order_flags.covers(order_flags.LEFTOVER_CANCEL, book):
        return _answer(OFF)
    if _in_analyze_mode() != (book == order_flags.SANDBOX_BOOK):
        return _answer(OTHER_MODE)
    user, api_key = _owner()
    if not (user and api_key):
        return _answer(NO_LOGIN)
    if book == order_flags.SANDBOX_BOOK:
        return _handle(book, exchange, symbol, named, _Sandbox(api_key))
    from database.auth_db import get_auth_token_broker

    token, broker = get_auth_token_broker(api_key)
    if not token or str(broker or "").lower() != "upstox":
        return _answer(NO_LOGIN)
    waits = approval.why_not_at_once(api_key)
    if waits is not None:
        return _answer(waits)
    return _handle(book, exchange, symbol, named, _Live(api_key, token, broker))


class _Live:
    """Upstox's books and the app's own Live cancel."""

    def __init__(self, api_key: str, token: str, broker: str) -> None:
        self.api_key, self.token, self.broker = api_key, token, broker

    def read(self, exchange: str, symbol: str) -> leftover_books.Books:
        return leftover_books.live(self.token, exchange, symbol, _now())

    def sourced(self, books: leftover_books.Books, order_ids: set[str]) -> leftover_books.Books:
        return leftover_books.with_sources(books, order_ids, self.token)

    def cancel(self, order_id: str) -> tuple[bool, int]:
        from services.cancel_order_service import cancel_order_with_auth

        if approval.why_not_at_once(self.api_key) is not None:  # switched since it was asked
            return False, 403
        original = {"orderid": order_id, "apikey": self.api_key, "strategy": STRATEGY}
        ok, _response, status = cancel_order_with_auth(
            order_id, self.token, self.broker, original, force_live=True
        )
        return bool(ok), status


class _Sandbox:
    """The sandbox's books and the app's own cancel in Analyze mode. The cancel names no broker:
    if the app left Analyze mode a moment ago it finds none and nothing is sent anywhere."""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def read(self, exchange: str, symbol: str) -> leftover_books.Books:
        from services.sandbox_service import get_user_id_from_apikey

        user_id = get_user_id_from_apikey(self.api_key)
        if not user_id:
            raise leftover_books.Unreadable("the sandbox's account")
        return leftover_books.sandbox(user_id, exchange, symbol)

    def sourced(self, books: leftover_books.Books, order_ids: set[str]) -> leftover_books.Books:
        return books  # the sandbox's own rows say who placed each order

    def cancel(self, order_id: str) -> tuple[bool, int]:
        from services.cancel_order_service import cancel_order_with_auth

        original = {"orderid": order_id, "apikey": self.api_key, "strategy": STRATEGY}
        ok, _response, status = cancel_order_with_auth(order_id, "", "", original)
        return bool(ok), status


def _handle(book: str, exchange: str, symbol: str, named: list[str] | None, pipe) -> dict:
    try:
        books = pipe.read(exchange, symbol)
        # Who placed an order is looked up only for those it matters for: first as if every
        # order were his, then with what the records say of the ones that leaves.
        own = [
            replace(order, source=rule.APP) if order.source == rule.UNKNOWN else order
            for order in books.orders
        ]
        first = rule.judge(exchange, books.held, own, books.fills, _now(), books.listed)
        if first.state in (rule.UNCHECKED, rule.HELD) or not (first.cancel or first.left):
            return _answer(first.state)
        asked = {first.closed_by, *first.cancel, *first.left}
        books = pipe.sourced(books, asked)
        said = rule.judge(exchange, books.held, books.orders, books.fills, _now(), books.listed)
    except leftover_books.Unreadable as exc:
        logger.warning(f"Orders left working for {symbol} were not judged: {exc} was not read")
        return _answer(rule.UNCHECKED)
    by_id = {order.id: order for order in books.orders}
    closing = by_id.get(said.closed_by)
    if closing is None:
        return _answer(said.state)
    if said.cancel and exit_guard.why_busy(book, exchange, symbol, closing.product):
        return _answer(BUSY)  # an exit of it is on its way: the books may be about to change
    results = [
        _told(by_id[order_id], books, LEFT, why)
        for order_id, why in said.left.items()
        if named is None or order_id in named
    ]
    for order_id in said.cancel:
        if named is not None and order_id not in named:
            continue
        order = by_id[order_id]
        if not CLAIMS.take(book, order_id):
            results.append(_told(order, books, ASKED_BEFORE))
            continue
        logger.info(f"Cancelling an order left working on {symbol}: its position has closed")
        results.append(_told(order, books, _cancelled(pipe, exchange, symbol, order)))
    return _answer(said.state, closed_by=_closed_by(closing), results=results)


def _closed_by(closing: rule.Order) -> str:
    if closing.source == rule.WATCH:
        return "watch"
    return {rule.STOP: "stop", rule.LIMIT: "target"}.get(closing.kind, "market")


def _cancelled(pipe, exchange: str, symbol: str, order: rule.Order) -> str:
    """Send the one cancel, and say what became of the order."""
    try:
        ok, status = pipe.cancel(order.id)
    except Exception:  # it broke on its way: it may have gone
        logger.exception("An order left working could not be cancelled")
        ok, status = False, 500
    if ok:
        return CANCELLED
    unsure = not (400 <= int(status or 500) < 500)
    try:
        now = next(
            (each for each in pipe.read(exchange, symbol).orders if each.id == order.id), None
        )
    except Exception:
        logger.warning("What became of an order whose cancel did not go could not be read")
        now = None
    if now is not None and now.filled > order.filled:
        return FILLED
    if now is not None and now.state in (rule.CANCELLED, rule.REJECTED, rule.COMPLETE):
        return CANCELLED if unsure else ENDED
    return NOT_CONFIRMED if unsure else REFUSED


def _told(order: rule.Order, books: leftover_books.Books, outcome: str, why: str = "") -> dict:
    """One order for the words the owner reads: what it is, never its number."""
    row = books.rows.get(order.id, {})
    return {
        "orderid": order.id,
        "outcome": outcome,
        "why": why,
        "side": order.side,
        "kind": "stop" if order.kind == rule.STOP else "target",
        "quantity": order.quantity,
        "filled": order.filled,
        "trigger": leftover_books._number(row.get("trigger_price")),
        "price": leftover_books._number(row.get("price")),
    }
