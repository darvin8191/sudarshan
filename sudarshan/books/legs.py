"""The legs picked on the option chain, placed from one confirmation (M11.7).

``POST /sudarshan/books/api/legs`` (``blueprints/sudarshan_books.py``) hands one confirmed set here:
two to four contracts, each with its side, quantity, product and price rule. This module

1. refuses the whole set in words, with nothing sent, when the setting (``SUDARSHAN_LEGS_TOGETHER``)
   does not cover the book, the app is not in the mode the screen showed, Upstox is not logged in,
   Semi-Auto mode is on or could not be read (``approval``, asked again before each leg), a leg is
   not whole lots of a contract in today's list, an exit of a leg's
   position is on its way, another set is still being placed, the same legs were placed a moment
   ago, or the risk layer refuses any leg (``sudarshan.guard.batch.basket``, as for a basket);
2. claims the request under the lock that checks it: one request places one set, once, however often
   it arrives;
3. places the legs one at a time with the app's own order call
   (``services.place_order_service.place_order_with_auth``, the one behind the order ticket): there
   is no second way to place an order. Bought legs go first, and the first sold leg waits until the
   order book shows every bought one filled, so an option is never sold without what hedges it;
4. stops at the first leg that is refused, not confirmed, not to be read, or bought and not filled
   in time, and when an exit of one of its contracts, or an Exit all, begins meanwhile. Nothing after it is sent and nothing before it is undone: the screen says what filled
   and offers the app's own Exit for it.

A leg takes the claim on its position while its order is sent (``exit_guard.EXITS.one``), as
every exit and every order that reduces a position does: an Exit tapped in the same instant is
refused with the sentence, and a leg whose position is busy with an exit, or held for an earlier
exit's order, is not sent and the set stops. Every leg does this, whichever way it trades.

In Live the hold is noted after a leg **on the closing side** (v0.27.0): a leg that sells what is
held is an exit of it, and an Exit tapped right after would be sized from books that do not show
the leg yet, so it is refused until the order book shows the leg's order ended. A leg that adds
(a buy with nothing held or a long, a sell with a short) notes none: an exit sized without it
closes less than is held, never more, and a hold for it kept every exit of the position back, the
server watch's stop included, with words about "the earlier exit" that were not true. Which it is
is read from Upstox's books right before the leg takes its claim, never under it
(``_may_close``): the positions rows corrected by the order book's fills. When they cannot say
(a read that failed, a row that is missing), the leg is taken for one that closes, and noted.

The pipe is decided once, for the whole set. Live passes ``force_live``, so switching the app to
Analyze mode in the middle cannot send the later legs to the sandbox. The sandbox names no broker,
so switching it to Live in the middle sends the later legs nowhere.

The set goes on if the phone goes away: the request holds one green thread (eventlet) or one pool
thread (gthread) while Upstox answers, nothing waits under a lock, and the record of what became of
each leg is kept in this process (gunicorn runs a single worker) for the screen to ask for. A
restart in the middle sends nothing more and forgets the record; Orders has every leg that went.
"""

from __future__ import annotations

import math
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from sudarshan.books import approval, exit_guard, leftover_books, order_flags, surface_exits
from sudarshan.books import fills as filled_book
from sudarshan.guard import batch as risk_batch
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: The name each leg's order carries: the payoff's own ticket's, so the app knows it as the owner's
#: own order (``leftover_books.OWN_SCREENS``).
STRATEGY = "Payoff"
MIN_LEGS, MAX_LEGS = 2, 4
#: The most lots a picked leg takes on the screen (``options/payoff.ts``, ``MAX_LOTS``).
MAX_LOTS = 5
EXCHANGES = ("NFO", "BFO")
PRODUCTS = ("NRML", "MIS")
PRICE_RULES = ("MARKET", "LIMIT")

#: What became of one leg.
WAITING = "waiting"  # its turn has not come
SENDING = "sending"
SENT = "sent"  # taken, and the order book has not shown it yet
WORKING = "working"  # in the book, waiting for its price
PART = "part"
FILLED = "filled"
REFUSED = "refused"
CANCELLED = "cancelled"  # taken, then cancelled before it filled whole
UNCONFIRMED = "unconfirmed"  # it may have reached the broker
NOT_SENT = "not_sent"  # the set stopped before it

#: Why a set stopped, beside a leg's own ``REFUSED``, ``CANCELLED`` and ``UNCONFIRMED``.
NOT_FILLED = "not_filled"  # a bought leg still waits, so no sold leg went
NOT_READ = "not_read"  # the order book did not show the leg just sent
TOO_SLOW = "too_slow"
EXITING = "exiting"  # an exit of one of its contracts, or an Exit all, began since the set did
LIMITS = "limits"  # the risk layer refused the set before anything was sent

#: How long a leg's own result is waited for, and how long the bought legs may take to fill before
#: the first sold one.
SETTLE_S, FILL_S = 3.0, 10.0
#: No leg is sent once a set has taken this long.
SENDS_FOR_S = 45.0
#: The order book is read again after this long, then after twice as long, up to a second.
LOOK_AGAIN_S, LOOK_AT_MOST_S = 0.25, 1.0
#: The same legs placed again this soon are asked about first.
SAME_LEGS_S = 120.0
#: The sets kept for the screen to ask about.
RUNS_KEPT = 40

_REQUEST = re.compile(r"[A-Za-z0-9-]{8,64}")

_NOTHING = "Nothing was sent."
OFF_SAID = (
    "Placing the legs together is off on this server. Nothing was sent. Trade the legs places them "
    "one at a time."
)
NO_LOGIN_SAID = f"Log in to Upstox first. {_NOTHING}"
SEMI_AUTO_SAID = (
    "Semi-Auto mode is on, so every order waits for your approval in the Action Center and the "
    f"legs cannot go one after another. {_NOTHING} Use Trade the legs, or switch to Auto."
)
MODE_UNREAD_SAID = (
    f"OpenAlgo could not read whether your orders wait for your approval. {_NOTHING} Try again in a "
    "moment."
)
#: The same, for a leg whose turn came after the mode was switched.
NOT_AT_ONCE_SAID = {
    approval.SEMI_AUTO: "Semi-Auto mode is on now, so this leg waits for your approval. It was "
    "not sent.",
    approval.UNREAD: "OpenAlgo could not read whether your orders wait for your approval, so this "
    "leg was not sent.",
}
NOT_READ_SAID = f"These legs could not be read. {_NOTHING} Open the payoff again and check them."
STILL_PLACING_SAID = (
    "Another set of legs is still being placed. Nothing more was sent. Wait for it, then check "
    "Orders."
)


class Refused(Exception):
    """The whole set is refused before any leg is sent."""

    def __init__(self, status: int, message: str, **more: Any) -> None:
        super().__init__(message)
        self.status, self.message, self.more = status, message, more


@dataclass
class Leg:
    """One leg as it was confirmed, and what became of it."""

    exchange: str
    symbol: str
    side: str
    quantity: int
    product: str
    pricetype: str
    price: float
    state: str = WAITING
    order_id: str = ""
    filled: int = 0
    average: float = 0.0
    over: bool = False  # its order has ended: nothing more will fill
    said: str = ""  # the broker's words for a refusal, or the risk layer's note

    @property
    def name(self) -> str:
        return exit_guard.trader_name((self.exchange, self.symbol, self.product))

    def order(self) -> dict[str, Any]:
        """The leg as the order ticket would send it."""
        return {
            "strategy": STRATEGY,
            "exchange": self.exchange,
            "symbol": self.symbol,
            "action": self.side,
            "quantity": self.quantity,
            "pricetype": self.pricetype,
            "product": self.product,
            "price": self.price,
            "trigger_price": 0,
            "disclosed_quantity": 0,
        }


@dataclass
class Run:
    """One confirmed set. Its legs change only under the lock of ``Runs``."""

    request: str
    book: str
    legs: list[Leg]
    at: float
    done: bool = False
    stopped: str = ""
    stopped_at: int | None = None

    def same_legs(self, other: Run) -> bool:
        def wanted(run: Run) -> list[tuple]:
            return sorted((leg.exchange, leg.symbol, leg.side, leg.quantity) for leg in run.legs)

        return wanted(self) == wanted(other)

    @property
    def may_have_sent(self) -> bool:
        return any(leg.state not in (WAITING, NOT_SENT, REFUSED) for leg in self.legs)

    def told(self) -> dict[str, Any]:
        """The set as the screen reads it."""
        return {
            "status": "success",
            "request": self.request,
            "book": self.book,
            "at": self.at,
            "done": self.done,
            "stopped": self.stopped,
            "stopped_at": self.stopped_at,
            "legs": [
                {
                    "exchange": leg.exchange,
                    "symbol": leg.symbol,
                    "action": leg.side,
                    "quantity": leg.quantity,
                    "product": leg.product,
                    "pricetype": leg.pricetype,
                    "price": leg.price,
                    "state": leg.state,
                    "orderid": leg.order_id,
                    "filled": leg.filled,
                    "average": leg.average,
                    "over": leg.over,
                    "said": leg.said,
                }
                for leg in self.legs
            ],
        }


class Runs:
    """The sets placed lately, and the one being placed in each book. Checked and claimed in one
    hold of a real lock, which is held for dict work only."""

    def __init__(self) -> None:
        self._lock = real_threading.Lock()
        self._runs: OrderedDict[str, Run] = OrderedDict()
        self._placing: dict[str, str] = {}

    def begin(self, run: Run, again: bool) -> dict[str, Any] | None:
        """Claim ``run``. None: it is this caller's to place. Otherwise what an earlier request
        with the same id has come to, and nothing is placed for this one.

        Raises:
            Refused: another set is being placed, or the same legs went a moment ago and the
                owner has not said to place them again.
        """
        with self._lock:
            known = self._runs.get(run.request)
            if known is not None:
                return known.told()
            if run.book in self._placing:
                raise Refused(409, STILL_PLACING_SAID)
            earlier = next(
                (
                    each
                    for each in reversed(self._runs.values())
                    if each.book == run.book
                    and run.at - each.at < SAME_LEGS_S
                    and each.may_have_sent
                    and each.same_legs(run)
                ),
                None,
            )
            if earlier is not None and not again:
                raise Refused(
                    409,
                    f"These same legs were sent at {exit_guard.clock(earlier.at)}. {_NOTHING} "
                    "Check Orders and Positions before placing them a second time.",
                    earlier=earlier.told(),
                )
            while len(self._runs) >= RUNS_KEPT:
                self._runs.popitem(last=False)
            self._runs[run.request] = run
            self._placing[run.book] = run.request
            return None

    def placing(self, book: str) -> bool:
        """Whether a set is being placed in ``book`` now (``begin`` asks again, under its lock)."""
        with self._lock:
            return book in self._placing

    def note(self, leg: Leg, **now: Any) -> None:
        with self._lock:
            for name, value in now.items():
                setattr(leg, name, value)

    def end(self, run: Run, stopped: str = "", at: int | None = None) -> None:
        """The set is over; a leg whose turn never came was not sent."""
        with self._lock:
            run.done, run.stopped, run.stopped_at = True, stopped, at
            for leg in run.legs:
                if leg.state == WAITING:
                    leg.state = NOT_SENT
            if self._placing.get(run.book) == run.request:
                del self._placing[run.book]

    def told(self, request: str) -> dict[str, Any] | None:
        """What a set has come to so far, or None when this process does not know it."""
        with self._lock:
            run = self._runs.get(request)
            return None if run is None else run.told()


RUNS = Runs()


# ---- the two pipes -------------------------------------------------------------------------------
@dataclass(frozen=True)
class Seen:
    """One order as the book shows it."""

    state: str
    filled: int
    average: float
    over: bool
    said: str = ""


def _seen(status: str, filled: int, wanted: int, average: float, said: str) -> Seen:
    if status == "complete":
        return Seen(FILLED if filled >= wanted else PART, filled, average, True)
    if status in ("rejected", "cancelled"):
        ended = PART if filled else REFUSED if status == "rejected" else CANCELLED
        return Seen(ended, filled, average, True, said)
    return Seen(PART if filled else WORKING, filled, average, False)


def _not_at_once(api_key: str) -> surface_exits.Answer | None:
    """A refusal when the mode, read right before the send, no longer lets an order go at once."""
    why = approval.why_not_at_once(api_key)
    if why is None:
        return None
    return False, {"status": "error", "message": NOT_AT_ONCE_SAID[why]}, 403


class _Live:
    """Upstox, through the app's own Live order call."""

    def __init__(self, api_key: str, token: str, broker: str) -> None:
        self.api_key, self.token, self.broker = api_key, token, broker

    def send(self, order: dict) -> surface_exits.Answer:
        from services.place_order_service import place_order_with_auth

        original = {**order, "apikey": self.api_key}
        return _not_at_once(self.api_key) or place_order_with_auth(
            order, self.token, self.broker, original, force_live=True
        )

    def statuses(self) -> dict[str, str] | None:
        """Upstox's order book for the hold of an earlier exit; None when it did not answer."""
        return surface_exits.upstox_statuses(self.token, self.broker)

    def look(self, wanted: dict[str, int]) -> dict[str, Seen]:
        """The orders in ``wanted`` (id: quantity) as Upstox's order book, read now, shows them."""
        upstox = leftover_books._upstox()
        try:
            rows = leftover_books._read(upstox.get_order_book, self.token)
        except leftover_books.Unreadable:
            return {}
        out = {}
        for row in rows:
            order_id = str(row.get("order_id") or "").strip()
            if order_id not in wanted:
                continue
            filled = filled_book._filled(row)
            if filled is None:
                continue
            out[order_id] = _seen(
                upstox.normalize_order_status(row.get("status")),
                filled,
                wanted[order_id],
                leftover_books._number(row.get("average_price")),
                str(row.get("status_message") or "").strip(),
            )
        return out


class _Sandbox:
    """The sandbox, through the app's own order call in Analyze mode. It names no broker: if the
    app leaves Analyze mode in the middle, the call finds none and nothing is sent anywhere."""

    token = broker = ""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def send(self, order: dict) -> surface_exits.Answer:
        from services.place_order_service import place_order_with_auth

        original = {**order, "apikey": self.api_key}
        return _not_at_once(self.api_key) or place_order_with_auth(order, "", "", original)

    def look(self, wanted: dict[str, int]) -> dict[str, Seen]:
        from database.sandbox_db import SandboxOrders as Orders
        from database.sandbox_db import db_session

        try:
            rows = (
                db_session.query(
                    Orders.orderid,
                    Orders.order_status,
                    Orders.filled_quantity,
                    Orders.average_price,
                    Orders.rejection_reason,
                )
                .filter(Orders.orderid.in_(list(wanted)))
                .all()
            )
        except Exception:
            logger.exception("The sandbox's orders could not be read for legs placed together")
            return {}
        finally:
            db_session.remove()  # nothing stays open over the wait for the next look
        return {
            row.orderid: _seen(
                str(row.order_status or "").lower(),
                int(row.filled_quantity or 0),
                wanted[row.orderid],
                float(row.average_price or 0),
                str(row.rejection_reason or "").strip(),
            )
            for row in rows
        }


# ---- what was asked ------------------------------------------------------------------------------
_now = time.time


def _in_analyze_mode() -> bool:
    from database.settings_db import get_analyze_mode

    return bool(get_analyze_mode())


def _pipe_for(user: str, book: str) -> _Live | _Sandbox:
    """Where this set goes, decided once; refused when it may not go there."""
    if not order_flags.covers(order_flags.LEGS_TOGETHER, book):
        raise Refused(403, OFF_SAID)
    if _in_analyze_mode() != (book == order_flags.SANDBOX_BOOK):
        now, shown = (
            ("Live", "Analyze mode")
            if book == order_flags.SANDBOX_BOOK
            else ("Analyze mode", "Live")
        )
        raise Refused(
            409,
            f"The app is in {now} now and this screen was opened in {shown}. {_NOTHING} Open the "
            "payoff again and check the legs.",
        )
    from database.auth_db import get_api_key_for_tradingview, get_auth_token_broker

    api_key = get_api_key_for_tradingview(user)
    if not api_key:
        raise Refused(403, NO_LOGIN_SAID)
    waits = approval.why_not_at_once(api_key)
    if waits is not None:
        raise Refused(409, SEMI_AUTO_SAID if waits == approval.SEMI_AUTO else MODE_UNREAD_SAID)
    if book == order_flags.SANDBOX_BOOK:
        return _Sandbox(api_key)
    token, broker = get_auth_token_broker(api_key)
    if not token or str(broker or "").lower() != "upstox":
        raise Refused(403, NO_LOGIN_SAID)
    return _Live(api_key, token, broker)


def _contract(symbol: str, exchange: str) -> Any:
    from database.token_db_enhanced import get_symbol_info

    return get_symbol_info(symbol, exchange)


def _on_tick(price: float, tick: float) -> bool:
    steps = price / tick
    return abs(steps - round(steps)) < 1e-6


def _leg(raw: Any) -> Leg:
    """One leg as asked, checked against today's contract list; never changed to fit."""
    if not isinstance(raw, dict):
        raise Refused(400, NOT_READ_SAID)
    exchange, symbol, side, product, rule = (
        raw.get(name) for name in ("exchange", "symbol", "action", "product", "pricetype")
    )
    quantity, price = raw.get("quantity"), raw.get("price") or 0
    if (
        exchange not in EXCHANGES
        or not (isinstance(symbol, str) and 0 < len(symbol) <= 64)
        or side not in ("BUY", "SELL")
        or product not in PRODUCTS
        or rule not in PRICE_RULES
        or isinstance(quantity, bool)
        or not isinstance(quantity, int)
        or isinstance(price, bool)
        or not isinstance(price, int | float)
        or not math.isfinite(price)
    ):
        raise Refused(400, NOT_READ_SAID)
    leg = Leg(exchange, symbol, side, quantity, product, rule, float(price))
    info = _contract(symbol, exchange)
    lot = int(getattr(info, "lotsize", 0) or 0)
    if info is None or lot <= 0:
        raise Refused(
            400,
            f"{leg.name} is not in today's contract list. {_NOTHING} Pick the leg again on the "
            "chain.",
        )
    if quantity <= 0 or quantity % lot or quantity > MAX_LOTS * lot:
        raise Refused(400, f"{leg.name}: choose 1 to {MAX_LOTS} whole lots of {lot}. {_NOTHING}")
    if rule == "MARKET":
        leg.price = 0.0
    else:
        tick = float(getattr(info, "tick_size", 0) or 0) or 0.05
        if leg.price <= 0 or not _on_tick(leg.price, tick):
            raise Refused(
                400,
                f"{leg.name}: a limit price goes in steps of ₹{tick:.2f}. {_NOTHING} Change the "
                "price and place again.",
            )
    return leg


def _legs(raw: Any) -> list[Leg]:
    """The legs in the order they go: bought first, then sold, each in the order asked."""
    if not isinstance(raw, list) or not MIN_LEGS <= len(raw) <= MAX_LEGS:
        raise Refused(400, NOT_READ_SAID)
    legs = [_leg(each) for each in raw]
    if len({(leg.exchange, leg.symbol) for leg in legs}) != len(legs):
        raise Refused(400, NOT_READ_SAID)
    return sorted(legs, key=lambda leg: leg.side != "BUY")  # a stable sort


def place(user: str, asked: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Place one confirmed set and say what became of every leg.

    Args:
        user: The owner's user name, from the session.
        asked: ``{"request", "mode", "legs", "again"}``: the id the screen gave this confirmation,
            the book it showed ("live" or "sandbox"), the legs, and whether the owner has said to
            place the same legs a second time.

    Returns:
        The set (``Run.told``) with 200, whether or not every leg went; or an error with a sentence
        and its status when the whole set was refused and nothing was sent.
    """
    try:
        request, book = asked.get("request"), asked.get("mode")
        if not isinstance(request, str) or not _REQUEST.fullmatch(request):
            raise Refused(400, NOT_READ_SAID)
        if book not in (order_flags.LIVE_BOOK, order_flags.SANDBOX_BOOK):
            raise Refused(400, NOT_READ_SAID)
        known = RUNS.told(request)  # asked again: what it came to, whatever has changed since
        if known is not None:
            return known, 200
        pipe = _pipe_for(user, book)
        run = Run(request, book, _legs(asked.get("legs")), at=_now())
        if RUNS.placing(book):  # said first: its legs hold their positions' claims meanwhile
            raise Refused(409, STILL_PLACING_SAID)
        for leg in run.legs:
            place = exit_guard.position_of(leg.exchange, leg.symbol, leg.product)
            busy = exit_guard.EXITS.why_busy(book, place) or _held_for_an_exit(book, place, pipe)
            if busy:
                raise Refused(409, f"{_NOTHING} {busy}")
        known = RUNS.begin(run, again=asked.get("again") is True)
        if known is not None:
            return known, 200
    except Refused as no:
        return {
            "status": "error",
            "message": no.message,
            "nothing_sent": True,
            **no.more,
        }, no.status
    stopped, at = UNCONFIRMED, None
    try:
        refusal = _over_a_limit(run, pipe)
        if refusal is not None:
            stopped = LIMITS
            return {"status": "error", "message": refusal, "nothing_sent": True}, 403
        stopped, at = _place_all(run, pipe)
    finally:
        RUNS.end(run, stopped, at)
    return RUNS.told(request) or run.told(), 200


def _over_a_limit(run: Run, pipe: _Live | _Sandbox) -> str | None:
    """The set held whole to the kill switch and the owner's limits, before any leg is sent."""
    orders = [leg.order() for leg in run.legs]
    original = {"apikey": pipe.api_key, "strategy": STRATEGY, "orders": orders}
    found = risk_batch.basket({"orders": orders, "apikey": pipe.api_key}, pipe.token, original)
    if found is None:
        return None
    _ok, answer, _status = found
    said = answer.get("message") if isinstance(answer, dict) else None
    return said or f"The risk limits refused these legs. {_NOTHING}"


# ---- one leg after another -----------------------------------------------------------------------
_clock, _sleep = time.monotonic, time.sleep


def _place_all(run: Run, pipe: _Live | _Sandbox) -> tuple[str, int | None]:
    """Every leg in turn. Returns why it stopped and at which leg, or ``("", None)``."""
    began = _clock()
    bought = [leg for leg in run.legs if leg.side == "BUY"]

    def hedged() -> bool:
        return all(leg.state == FILLED for leg in bought)

    for index, leg in enumerate(run.legs):
        if leg.side == "SELL" and not hedged():
            _watch(run, pipe, lambda: hedged() or _ended(run) is not None, FILL_S)
            if _ended(run) is not None:
                return _why_ended(run)
            if not hedged():
                waits = next(i for i, each in enumerate(run.legs) if each.state != FILLED)
                return NOT_FILLED, waits
        if _clock() - began > SENDS_FOR_S:
            return TOO_SLOW, index
        if _exit_begun(run):
            return EXITING, index
        if not _send(run, leg, pipe):
            return (EXITING if leg.state == WAITING else leg.state), index
        _watch(run, pipe, lambda leg=leg: leg.over, SETTLE_S)
        if _ended(run) is not None:
            return _why_ended(run)
        if leg.state == SENT:
            return NOT_READ, index
    return "", None


def _exit_begun(run: Run) -> bool:
    """Whether he, or a stop of his, is getting out of one of these contracts meanwhile: what was
    bought to hedge a sold leg may be gone, though its order reads filled."""
    own = {leg.order_id for leg in run.legs if leg.order_id}
    return any(
        exit_guard.EXITS.exit_begun(
            run.book, exit_guard.position_of(leg.exchange, leg.symbol, leg.product), run.at, own
        )
        for leg in run.legs
    )


def _ended(run: Run) -> int | None:
    """The first leg whose order ended without filling whole."""
    return next(
        (i for i, leg in enumerate(run.legs) if leg.over and leg.state != FILLED),
        None,
    )


def _why_ended(run: Run) -> tuple[str, int]:
    index = _ended(run)
    state = run.legs[index].state
    return CANCELLED if state == PART else state, index


def _held_for_an_exit(
    book: str, position: exit_guard.Position, pipe: _Live | _Sandbox
) -> str | None:
    """Why a leg's order waits for an earlier exit of its position, whose order may still fill
    (Live; the order book is read only while such a hold is open)."""
    guard = exit_guard.EXITS
    if book != order_flags.LIVE_BOOK or position not in guard.placed_lately(book):
        return None
    return guard.hold_verdict(book, position, pipe.statuses(), order=True)


def _may_close(leg: Leg, pipe: _Live | _Sandbox) -> bool:
    """Whether this leg may be on the side that closes what is held of its position in Live, by
    Upstox's books read now: False only when they say it adds (nothing held, or held the way the
    leg trades). Books that cannot say read as "it may close"."""
    try:
        book = surface_exits.upstox_book(
            pipe.token, pipe.broker, leg.exchange, leg.symbol, leg.product, leg.side
        )
    except Exception:  # a read that broke says nothing of the position
        logger.exception("The books could not be read to tell whether a leg closes a position")
        return True
    if not (book.sized and book.positions_read and book.orders_read) or book.held is None:
        return True
    return surface_exits.closable(leg.side, book.held) > 0


def _send(run: Run, leg: Leg, pipe: _Live | _Sandbox) -> bool:
    """Send one leg's order, once, under the claim on its position. False when it was refused,
    may have gone unanswered, or was not sent because the position is busy (the leg then still
    reads ``WAITING``, with why)."""
    live = run.book == order_flags.LIVE_BOOK
    guard = exit_guard.EXITS
    position = exit_guard.position_of(leg.exchange, leg.symbol, leg.product)
    # Read before the claim is taken, so that nothing waits on Upstox under it. A position
    # opened the other way in the moment between is the one case this misses: its exit is then
    # sized without this leg, as it was before v0.27.0.
    closes = live and _may_close(leg, pipe)
    with guard.one(run.book, position, order=True) as busy:
        if busy is None:
            busy = _held_for_an_exit(run.book, position, pipe)
        if busy:
            logger.warning(f"A leg for {leg.symbol} was not sent: its position is busy")
            RUNS.note(leg, said=busy)
            return False
        RUNS.note(leg, state=SENDING)
        went = True  # until the answer says it did not
        order_id = ""
        try:
            ok, answer, status = pipe.send(leg.order())
            answer = answer if isinstance(answer, dict) else {}
            order_id = str(answer.get("orderid") or "").strip()
            went = not surface_exits.refused((ok, answer, status))
        except Exception:  # it broke on its way: it may have gone
            logger.exception("A leg placed together with others could not be sent")
            ok, answer = False, {}
        finally:
            if closes and went:
                # Before the claim is let go: the next exit or order on this contract waits until
                # the order book shows this one ended (or, with no order named, as a close does).
                # A leg that adds notes nothing: no exit of the position has to wait for it.
                guard.placed(run.book, position, (order_id,) if order_id else (), leg.side)
    said = str(answer.get("message") or "").strip()
    if ok and order_id:
        RUNS.note(leg, state=SENT, order_id=order_id, said=said)
        return True
    if not went:
        RUNS.note(leg, state=REFUSED, over=True, said=said)
    else:
        RUNS.note(leg, state=UNCONFIRMED, order_id=order_id)
    return False


def _watch(run: Run, pipe: _Live | _Sandbox, settled: Any, limit: float) -> None:
    """Look at the set's orders until ``settled()`` or for ``limit`` seconds."""
    ends, pause = _clock() + limit, LOOK_AGAIN_S
    while True:
        going = {leg.order_id: leg for leg in run.legs if leg.order_id and not leg.over}
        for order_id, seen in pipe.look({i: leg.quantity for i, leg in going.items()}).items():
            RUNS.note(
                going[order_id],
                state=seen.state,
                filled=seen.filled,
                average=seen.average,
                over=seen.over,
                said=seen.said or going[order_id].said,
            )
        if settled() or _clock() + pause > ends:
            return
        _sleep(pause)
        pause = min(pause * 2, LOOK_AT_MOST_S)
