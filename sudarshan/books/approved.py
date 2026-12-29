"""What becomes of an order that waited in the Action Center once the owner approves it (D22, M6.9).

**A close goes at what is held now** (``close``). An order that closes a position waits in Semi-Auto as
a plain order for what was held as it was pressed: the scalping terminal's Close, Close all and stop,
and from v0.29.0 every other single order of the app's own that only closed or reduced then
(``kept.py``, ``compared.py``). Approved after an Exit, a second close or a stop had already closed the
position, that order opened one the other way round, outside the one-at-a-time rule every exit is
under. It is approved into the claim every exit takes (``exit_guard``), and both books are read under
it: less is held, only that goes; nothing, or the other side, and nothing goes; the books cannot say,
and nothing goes and the page says what to do. Never more than was asked. An approval is one attempt:
whatever came of it, the row in the Action Center ends (``left``), and the claim is let go with it. So
the books are read for each approval, never for a close before it: a refusal the scalping terminal or
a strategy got a moment ago is not its answer (``fresh``).

- **At market** it is an exit like any other, with the hold after it.
- **A stop, a target, a limit order** (``rests``) is sized the same way under the claim, and then only
  waits at its price: it leaves no hold that would refuse Exit or the server's own stop, his other
  resting orders do not make it smaller (each stands for the whole, as when it is placed in Auto), and
  one made smaller stays in whole lots. When what is held cannot be read it waits on, to be approved
  again: his stop is not lost to a slow Upstox. So it does while an exit of the position is in its
  way (being placed, not seen ended, or a market order still working), and the words name it.
- **A Protect** is the same for shares: what is still in Holdings, less what was sold today.
- **One that was never compared** (``NOT_COMPARED``) goes only if it closes what is held now. It could
  be an entry, so where it would open, add to or turn a position nothing is sent and it waits on, with
  what to do.
- **A basket of which some orders closed** as it was kept (``LEGS``) goes whole while each of them still
  does, and else not at all (``approved_basket``).
- **An alert's resting order beside a close of its contract** in one Approve all (``BESIDE``,
  ``kept.Press``) is held to the same: sent as it is, it would rest on for a position the same press
  closed.

**What Upstox does not list yet is not known** (``compared.SENT``). An order approved a moment ago can be
missing from Upstox's order book for a moment. A close sized without it would count the position twice, so it
waits on until the book lists it.

**What an approval did is said.** OpenAlgo answers an approval that placed nothing with "Order
approved but execution failed", and the reason in a field no screen shows; and one that placed two of
a basket's three orders with "Order approved and executed successfully". Both leave the owner
believing something went that did not. The page names the mode it is in (``expected_mode``), and for
such a request the words are these; any other caller of the two routes is answered as before, byte
for byte (``said`` and ``all_said`` give None).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any

from sudarshan.books import (
    compared,
    exit_guard,
    expected_mode,
    kept,
    protect_check,
    split_close,
    surface_exits,
)
from sudarshan.books.surface_exits import (
    ELSEWHERE,
    NO_POSITION,
    OTHER_WAY,
    UNCONFIRMED,
    WORKING,
    Answer,
    Book,
)
from utils.httpx_client import UNANSWERED_ORDER_MESSAGE
from utils.logging import get_logger

logger = get_logger(__name__)

NOT_CONFIRMED = (
    "The order was approved, but it is not confirmed: it may have gone through. Check Orders "
    "before you place it again."
)
NO_LOGIN = (
    "The order was approved, but nothing was sent: the app is not logged in to Upstox. Log in, then "
    "place the order again."
)
_NO_LOGIN_ANSWER = "Authentication failed"  # services/pending_order_execution_service.py

#: Why a close sent nothing, by ``exit_once``'s own reason: ``{0}`` the contract, ``{1}`` its product.
#: The other reasons (an exit on its way, or not seen ended) keep the sentence they came with.
_NOTHING_SENT = {
    UNCONFIRMED: "How much you hold in {0} could not be read just now. Use Exit in Positions if it is "
    "still open.",
    NO_POSITION: "{0} is no longer held as {1}.",
    OTHER_WAY: "{0} is held the other way as {1} now, so this close would add to it. Check Positions.",
    ELSEWHERE: "{0} is no longer held as {1}, but it is held in another product. Use Exit in Positions "
    "to close that.",
}
#: The same for a contract with no row in Upstox's positions: there is no Exit for it in Positions.
_NOT_LISTED = (
    "Upstox's positions do not list {0} just now, so how much you hold of it is not known. Look in "
    "the Upstox app, and close it there with a market order if it is still open."
)
#: The same for shares: today's position is closed, and what is held for longer is not in it.
_NO_SHARES_TODAY = (
    "{0} is no longer in today's positions. Shares you hold for longer stand in Holdings: sell them "
    "from there."
)
#: The same for a Protect, which is about what stands in Holdings.
_NO_SHARES = (
    "Your Holdings, less what you sold today, show no {0} left to protect. Check Holdings, and set "
    "Protect again there if you still hold it."
)
#: What a smart order to size 0 (an alert's exit) answers from flat, with a 500 and no mark: it sent
#: nothing (``broker/upstox/api/order_api.place_smartorder_api``).
_NOTHING_TO_EXIT = "No open position found. Not placing exit order."
#: The same for a market order open in the sandbox, which is no order at Upstox.
_ON_ITS_WAY = "An exit for {0} is already on its way. Check Orders."

#: How an approved order is held to what is held now (``terms``).
CLOSE, NOT_COMPARED, BESIDE, LEGS = "close", "not_compared", "beside_a_close", "legs"
#: Why nothing was sent, beside ``exit_once``'s own reasons: less is held than one lot; an order
#: approved a moment ago is not in Upstox's order book yet; the order cannot be held to it at all.
_LESS_THAN_A_LOT, _UNSEEN, _NOT_ONE_ORDER = "less_than_a_lot", "unseen", "not_one_order"

_WAITS_ON = "Nothing was sent, and this order still waits here."
_LEFT_BESIDE = (
    "Nothing was sent, and this order still waits here, because a close of the same contract was "
    "approved with it."
)
#: What it would do instead of closing: ``{0}`` the contract, ``{1}`` its product, ``{2}`` long or
#: short, ``{3}`` how much, ``{4}`` what the order is for, ``{5}`` its side in words.
_WOULD = {
    compared.OPENS: "You hold no {0} as {1} now, so this would open a {5} position.",
    compared.ADDS: "{0} is {2} {3} as {1} already, so this would add to it.",
    compared.TURNS: "{0} is {2} only {3} as {1} now, so this order for {4} would close that and open a "
    "{5} position.",
}
_IF_MEANT = {
    compared.OPENS: "to open one",
    compared.ADDS: "to add to it",
    compared.TURNS: "to do that",
}
_NOT_READ = "How much you hold in {0} could not be read just now. Approve it again in a moment."
_NOT_READ_LISTED = (
    "Upstox's positions do not list {0} just now, so how much you hold of it is not known. Look in "
    "the Upstox app, then approve this order again or reject it."
)
_NOT_SEEN = (
    "Upstox's order list does not show an order for {0} that you approved a moment ago yet, so how "
    "much you still hold is not known. Approve this one again in a moment."
)
#: A stop, a target, a limit order or a Protect that could not be placed because an exit of its
#: position is in the way just now: ``{0}`` what it is, ``{1}`` the contract. It is not his exit
#: that was held back, so the sentence it came with ("exit again") is not said of it.
_NOT_PLACED_YET = {
    surface_exits.BUSY: "Your {0} on {1} is not placed yet: another order for it was being placed at "
    "that moment. Approve this one again.",
    surface_exits.EARLIER: "Your {0} on {1} is not placed yet: an exit of it that went out a moment "
    "ago has not ended yet. Look at Orders, then approve this one again: it is sized on what is left "
    "then.",
    WORKING: "Your {0} on {1} is not placed yet: a market order that closes it is still working. "
    "When that has ended in Orders, approve this one again: it is sized on what is left then.",
}
#: The same while a conversion holds the position. It can last a minute, or as long as Upstox's figures
#: do not add up: "another order was being placed at that moment" would send him round for ever.
_CONVERTED = (
    "Your {0} on {1} is not placed yet: the position was converted to another product, and Upstox's "
    "positions do not show that yet, or do not add up with today's orders. Look at Positions in a "
    "minute, then approve this one again. If it still says this, place it in the Upstox app and "
    "reject this one."
)
_WHAT_RESTS = {"SL": "stop", "SL-M": "stop", "LIMIT": "target or limit order"}

#: Approve all names this many of the orders that did not go as asked; the page lists every one.
NAMED_AT_MOST = 3


def terms(kind: str, order: dict[str, Any], note: kept.Note, beside: bool = False) -> str | None:
    """How an approved order is held to what is held now, or None when it goes as it was placed.
    ``beside``: it is one that ``kept.Press.beside_a_close`` names."""
    if beside:
        return BESIDE
    if kind in kept.SINGLE:
        if note.closes:
            return CLOSE
        never = compared.never_closes(compared.of(order), order.get("action"))
        return NOT_COMPARED if note.not_compared and not never else None
    if kind == kept.BASKET:
        return LEGS if note.closing_legs else None
    protects = kind == kept.GTT and note.decided_in is not None
    return CLOSE if protects and protect_check.is_protect(order) else None


def shown(order_data: dict[str, Any], kind: str) -> dict[str, Any]:
    """What the Action Center's page is told of a waiting order's note, beside the order: the mode it was
    placed in, and how its approval will hold it. That is ``terms``, so the words beside an order and
    what its approval does cannot differ. Empty for an order without a note."""
    order, note = kept.taken(order_data)
    said: dict[str, Any] = {"placed_in": note.placed_in} if note.placed_in else {}
    held_to = terms(kind, order, note)
    if held_to == LEGS:
        return {**said, kept.CLOSING_LEGS: len(note.closing_legs)}
    found = {CLOSE: kept.CLOSES, NOT_COMPARED: kept.UNREAD}.get(held_to or "")
    return {**said, found: True} if found else said


#: Why an approval sent nothing when the books were read for it, and no exit of the position is in the way:
#: by what is held it would not have closed.
_CLOSES_NOTHING = frozenset(
    {NO_POSITION, OTHER_WAY, ELSEWHERE, _LESS_THAN_A_LOT}
    | {compared.OPENS, compared.ADDS, compared.TURNS}
)


def closed_nothing(answer: Answer) -> bool:
    """Whether an approval is known to have closed nothing, and nothing else to be closing the position:
    it sent nothing because of what is held (``kept.Press``). False for any other answer."""
    _ok, response, _status = answer
    body = response if isinstance(response, dict) else {}
    return body.get("nothing_sent") is True and body.get("why") in _CLOSES_NOTHING


def went(order: dict[str, Any], answer: Answer) -> None:
    """Note the orders an approval sent to Upstox, or may have sent (``compared.SENT``). The sandbox
    shows its own at once."""
    ok, response, _status = answer
    if not isinstance(response, dict) or response.get("mode") == expected_mode.ANALYZE:
        return
    if not ok and not surface_exits.refused(answer) and order.get("symbol"):
        compared.SENT.note(order["symbol"])
    for each in (response, *_parts(response)):
        symbol = each.get("symbol") or response.get("symbol") or order.get("symbol")
        lost = each.get("message") == UNANSWERED_ORDER_MESSAGE
        if symbol and (each.get("orderid") or lost):
            compared.SENT.note(symbol, each.get("orderid"))


def close(
    kind: str,
    order: dict[str, Any],
    api_key: str,
    auth_token: str,
    broker: str,
    held_to: str = CLOSE,
) -> Answer:
    """Send an approved order at what is held now, never more than it asked, or not at all.

    Args:
        kind: ``placeorder``, ``splitorder`` for one larger than an order may be, ``placegttorder``;
            any other kind can only be ``BESIDE`` and is left waiting.
        order: The order as it was kept, without the app's note; its quantity is made smaller here
            when less is held.
        api_key, auth_token, broker: The owner's session, as the order's service takes it.
        held_to: ``terms``.

    Returns:
        The service's own answer, with ``sent_quantity`` and ``asked_quantity`` when it was made
        smaller; or a refusal (424, ``nothing_sent``) without calling it, with
        ``kept.STILL_WAITS`` when the order is to wait on.
    """
    from database.settings_db import get_analyze_mode

    # As its own service reads it: a Protect at stage sandbox goes there whatever the app's mode.
    sandbox = get_analyze_mode() or (kind == kept.GTT and protect_check.sandbox_only(order))
    switched = expected_mode.refusal(sandbox)
    if switched:  # before any book is read; the service asks again on the read that picks its pipe
        return switched
    asked = _Asked.of(kind, order, held_to)
    if kind != kept.GTT and kind not in kept.SINGLE:
        said = "Approve it by itself if you still want it, or reject it."
        return asked.not_sent(surface_exits.held_answer(said, 424, _NOT_ONE_ORDER), listed=True)
    # The book read below and the pipe the order takes are one: a request that named no mode is held
    # to the mode it was judged in.
    with expected_mode.expecting(expected_mode.ANALYZE if sandbox else expected_mode.LIVE):
        return _sized_and_sent(asked, bool(sandbox), api_key, auth_token, broker)


@dataclass
class _Asked:
    """One approved order, and what was found of it under the claim."""

    kind: str
    order: dict[str, Any]
    held_to: str
    position: exit_guard.Position
    side: str
    quantity: int
    rests: bool
    still_held: int = 0  # what was left to close, before whole lots
    converted: bool = False  # a conversion of the position is what is in its way

    @classmethod
    def of(cls, kind: str, order: dict[str, Any], held_to: str) -> _Asked:
        side = str(order.get("action") or "").strip().upper()
        quantity = int(float(order.get("quantity") or 0))
        rests = kept.rests(order, kind)
        return cls(kind, order, held_to, compared.of(order), side, quantity, rests)

    @property
    def counts_holdings(self) -> bool:
        """Whether what stands in Holdings is what it sells: a Protect, and a delivery sell that is
        not known to close today's position."""
        shares = compared.for_delivery(self.position) and self.side == "SELL"
        return shares and (self.kind == kept.GTT or self.held_to != CLOSE)

    def judge(self, sandbox: bool, lot: int | None) -> surface_exits.Judge:
        """What may be sent, from the book read under the claim (``surface_exits.sized``)."""

        def judged(
            position: exit_guard.Position, side: object, quantity: object, book: Book
        ) -> tuple[int, tuple | None]:
            held = compared.held_of(position, side, book)
            unseen = not sandbox and compared.SENT.unlisted(position[1], book.statuses)
            not_known = 0, (_NOT_SEEN.format(self._name()), 424, _UNSEEN)
            if self.held_to != CLOSE:
                if unseen:
                    return not_known
                held = 0 if held is None and book.closed_out else held
                if held is not None and not book.working:
                    does = compared.effect(side, self.quantity, held)
                    if does != compared.CLOSES:
                        return 0, (self._would(does, held), 424, does)
            goes, refusal = surface_exits.sized(position, side, quantity, replace(book, held=held))
            if refusal is not None:
                return 0, refusal
            if unseen:
                return not_known
            self.still_held = goes
            if self.rests and goes < self.quantity:
                return self._in_whole_lots(goes, lot)
            return goes, None

        return judged

    def _name(self) -> str:
        return exit_guard.trader_name(self.position)

    def _what(self) -> str:
        """What a resting order is, in the owner's words."""
        if self.kind == kept.GTT:
            return "Protect"
        kind = str(self.order.get("pricetype") or "").strip().upper()
        return _WHAT_RESTS.get(kind, "order")

    def _in_whole_lots(self, goes: int, lot: int | None) -> tuple[int, tuple | None]:
        whole = goes - goes % lot if lot else 0
        if whole:
            return whole, None
        less = f"less than one lot of {lot}" if lot else "and its lot size is not known just now"
        said = f"You hold {goes} of {self._name()} as {self.position[2]} now, {less}."
        return 0, (said, 424, _LESS_THAN_A_LOT)

    def _would(self, does: str, held: int) -> str:
        """What the order would do instead of closing, and what to do then."""
        if self.counts_holdings:
            left = f"only {held}" if held else "none"
            return f"You hold {left} of {self._name()} now, and this sells {self.quantity}. " + (
                "Reject it, or place it again for what you hold."
            )
        way = "long" if held > 0 else "short"
        said = _WOULD[does].format(
            self._name(), self.position[2], way, abs(held), self.quantity, self.side.lower()
        )
        if self.held_to == BESIDE:
            return f"{said} Approve it by itself if you mean {_IF_MEANT[does]}, or reject it."
        return f"{said} Reject it, or place it again if you mean {_IF_MEANT[does]}."

    def not_sent(self, answer: Answer, listed: bool) -> Answer:
        """``answer``, a refusal of ``exit_once``'s own, as the approval ends with it: in this page's
        words, and with ``kept.STILL_WAITS`` when the order waits on."""
        _ok, response, _status = answer
        why = response.get("why")
        # One that rests waits on while an exit is in its way, too: ended there, a stop for what a
        # part close leaves was gone with nothing placed (v0.29.0 review, 1).
        in_the_way = self.rests and why in _NOT_PLACED_YET
        waits = (
            self.held_to != CLOSE
            or why == _UNSEEN
            or (self.rests and why == UNCONFIRMED)
            or in_the_way
        )
        ours = self._why_not(why, listed, waits)
        name, product = self._name(), self.position[2]
        said = ours.format(name, product) if ours else str(response.get("message") or "")
        if in_the_way:
            converted = self.converted and why == surface_exits.BUSY
            said = (_CONVERTED if converted else _NOT_PLACED_YET[why]).format(self._what(), name)
        body = {**response, "message": said}
        if waits:
            body[kept.STILL_WAITS] = (
                f"{_LEFT_BESIDE if self.held_to == BESIDE else _WAITS_ON} {said}"
            )
        # Not 409: the approve routes read that as "another request is sending this very order".
        return False, body, 424

    def _why_not(self, why: object, listed: bool, waits: bool) -> str | None:
        """Our words for ``exit_once``'s reason; None keeps the sentence it came with."""
        if why == UNCONFIRMED:
            if waits:
                return _NOT_READ if listed else _NOT_READ_LISTED
            return _NOTHING_SENT[UNCONFIRMED] if listed else _NOT_LISTED
        if why in (NO_POSITION, OTHER_WAY, ELSEWHERE):
            if self.kind == kept.GTT:
                return _NO_SHARES
            if compared.for_delivery(self.position):
                return _NO_SHARES_TODAY
        return _NOTHING_SENT.get(str(why))


def _sized_and_sent(
    asked: _Asked, sandbox: bool, api_key: str, auth_token: str, broker: str
) -> Answer:
    """Read what is held under the claim, and send what the order may then send."""
    order, listed = asked.order, True
    where = (order.get("exchange"), order.get("symbol"), asked.position[2])
    judge = asked.judge(sandbox, _lot(asked.position) if asked.rests else 1)
    reader = surface_exits.book_reader(api_key, auth_token, broker)

    def resize(quantity: int) -> None:
        order["quantity"] = quantity

    def send() -> Answer:
        return _send(asked.kind, order, api_key, auth_token, broker)

    def read(*of: object) -> Book:
        nonlocal listed
        book = (
            compared.sandbox_book(api_key, asked.position, asked.side) if sandbox else reader(*of)
        )
        listed = book.listed
        if not asked.counts_holdings:
            return book
        return compared.shares_book(book, sandbox, api_key, auth_token, broker, asked.position)

    def read_in_time(*of: object) -> Book:
        # Nothing may be sent at the end of it, so the position is not claimed for the two minutes
        # one read of Upstox's can take: an Exit pressed meanwhile would be refused.
        from sudarshan.guard import readers

        with readers.limited():
            return read(*of)

    read_book = read if asked.held_to == CLOSE and not asked.rests else read_in_time
    if sandbox:
        answer = _once_in_the_sandbox(asked, send, resize, lambda: read_book(*where), judge)
    else:
        answer = surface_exits.exit_once(
            "live",
            *where,
            send,
            side=asked.side,
            quantity=asked.quantity,
            read_book=read_book,
            resize=resize,
            fresh=True,  # its answer ends the row: never what a close before it was told
            # Another close may still wait here, or a stop may be set: a refusal that sends him to
            # the Upstox app says to close there with a market order, so that both cannot fill.
            tries_again=True,
            rests=asked.rests,
            judge=judge,
        )
    ok, response, status = answer
    if ok:
        smaller = isinstance(response, dict) and response.get("sent_quantity")
        found = {"asked_quantity": asked.quantity, "held_quantity": asked.still_held}
        rests = {"rests": asked.kind} if asked.rests else {}
        return (ok, {**response, **found, **rests}, status) if smaller else answer
    if surface_exits.held(response, status):
        book = "sandbox" if sandbox else "live"
        asked.converted = exit_guard.EXITS.converted(book, asked.position)
        return asked.not_sent(answer, listed)
    return surface_exits.not_confirmed(answer)


def _lot(position: exit_guard.Position) -> int | None:
    """The contract's lot from the instrument list, 1 for shares; None when it is not known."""
    from database.token_db import get_symbol_info

    if position[0] in ("NSE", "BSE"):
        return 1
    listed = get_symbol_info(position[1], position[0])
    size = getattr(listed, "lotsize", None)
    return int(size) if size and int(size) > 0 else None


def _send(kind: str, order: dict[str, Any], api_key: str, auth_token: str, broker: str) -> Answer:
    """Hand the order to its own OpenAlgo service, as an approval of any other order does."""
    session = {"api_key": api_key, "auth_token": auth_token, "broker": broker}
    if kind == kept.GTT:
        from services.place_gtt_order_service import place_gtt_order

        return place_gtt_order(order_data=order, **session)
    if kind == "splitorder":
        from services.split_order_service import split_order

        return split_close.sent(lambda: split_order(split_data=order, **session))
    from services.place_order_service import place_order

    return place_order(order_data=order, **session)


def _once_in_the_sandbox(
    asked: _Asked,
    send: Callable[[], Answer],
    resize: Callable[[int], None],
    read: Callable[[], Book],
    judge: surface_exits.Judge,
) -> Answer:
    """``surface_exits.exit_once`` for the sandbox, which it leaves alone: the claim the app's Exit
    takes there too, and the sandbox's own books. They show an exit the moment it is placed, so no
    hold is noted after it."""
    position = asked.position
    with exit_guard.EXITS.one("sandbox", position, rests=asked.rests) as busy:
        if busy:
            return surface_exits.held_answer(busy, why=surface_exits.BUSY)
        quantity, refusal = judge(position, asked.side, asked.quantity, read())
        if refusal is not None:
            said, status, why = refusal
            if why == WORKING:  # in the sandbox, not at Upstox
                said = _ON_ITS_WAY.format(exit_guard.trader_name(position))
            return surface_exits.held_answer(said, status, why)
        if quantity == asked.quantity:
            return send()
        resize(quantity)
        ok, response, status = send()
        return ok, ({**response, "sent_quantity": quantity} if ok else response), status


def left(response: Any) -> str:
    """The state an approval that placed nothing leaves its row in: ``no_action`` for a close that
    sent nothing by its own rule, else OpenAlgo's ``rejected``."""
    from database.action_center_db import NO_ACTION

    nothing_sent = isinstance(response, dict) and (
        response.get(surface_exits.HELD) is True or response.get("message") == _NOTHING_TO_EXIT
    )
    return NO_ACTION if nothing_sent else "rejected"


def _parts(response: dict[str, Any]) -> list[dict[str, Any]]:
    """The single orders of a basket, a split or an options order, however deep they are kept."""
    found: list[dict[str, Any]] = []
    for part in response.get("results") or []:
        if isinstance(part, dict):
            inner = part.get("split_results")
            found += _parts({"results": inner}) if isinstance(inner, list) else [part]
    return found


def _went(part: dict[str, Any]) -> bool:
    return part.get("status") == "success" and bool(part.get("orderid"))


def _ended(sentence: object) -> str:
    text = str(sentence or "").strip()
    return text if not text or text[-1] in ".!?" else f"{text}."


def _why(message: object) -> str:
    """Upstox's reason for a refusal, as a sentence and without its error code."""
    from broker.upstox.api.order_api import _refusal_words

    return _ended(_refusal_words({"message": message}))


def _made_smaller(body: dict[str, Any]) -> str:
    """What went of an order for more than was still held."""
    sent, asked, held = body["sent_quantity"], body["asked_quantity"], body.get("held_quantity")
    if not body.get("rests"):
        return f"Approved. Only {sent} of the {asked} was still held, so {sent} went out."
    placed = (
        f"Protect is set for {sent}" if body["rests"] == kept.GTT else f"it is placed for {sent}"
    )
    lots = "" if held in (None, sent) else ", in whole lots"
    return f"Approved. Only {held or sent} of the {asked} was still held, so {placed}{lots}."


def outcome(answer: Answer) -> str | None:
    """What there is to say of one approved order: None when all of it went out."""
    ok, response, _status = answer
    body = response if isinstance(response, dict) else {}
    if ok:
        parts = _parts(body)
        missing = [part for part in parts if not _went(part)]
        if not missing and body.get("asked_quantity"):
            return _made_smaller(body)
        if not missing:
            return None
        why = _why(missing[0].get("message") or missing[0].get("error"))
        went = len(parts) - len(missing)
        if body.get(surface_exits.PARTS_UNKNOWN) or any(
            part.get("message") == UNANSWERED_ORDER_MESSAGE for part in missing
        ):
            return (
                f"Approved. {went} of its {len(parts)} orders went out; the rest are not confirmed and "
                "may have gone through. Check Orders before you place any of them again."
            )
        return f"Approved, but only {went} of its {len(parts)} orders were placed. {why}".strip()
    if body.get("returned_to_pending") is True:  # RETURNED_TO_PENDING of the approval's service
        return str(body.get("message") or "")
    if body.get("message") == _NO_LOGIN_ANSWER:
        return NO_LOGIN
    if body.get("message") == _NOTHING_TO_EXIT:
        return "Approved, but nothing was sent. No open position was found."
    if body.get(surface_exits.HELD) is True:
        return f"Approved, but nothing was sent. {_ended(body.get('message'))}"
    if surface_exits.refused(answer):
        return f"The order was approved, but it was not placed. {_why(body.get('message'))}".strip()
    return NOT_CONFIRMED


def said(answer: Answer) -> str | None:
    """``outcome`` for the app's own page, which names its mode; None for every other caller, and
    when there is nothing to add to OpenAlgo's words."""
    return outcome(answer) if expected_mode.named() else None


def _name(order_data: str) -> str:
    """One waiting order as the page's words name it: its contract, or its underlying."""
    try:
        order = json.loads(order_data)
        symbol = order.get("symbol") or order.get("underlying")
    except (TypeError, ValueError, AttributeError):
        return ""
    return (
        exit_guard.trader_name((str(order.get("exchange") or ""), str(symbol), ""))
        if symbol
        else ""
    )


def all_said(orders: Iterable[tuple[str, Answer]]) -> str | None:
    """Approve all, for the app's own page: how many orders went out and why the rest did not, each
    by name. ``orders``: the order as it was kept (its JSON text), and its answer. None when each
    went out whole, and for every other caller."""
    if not expected_mode.named():
        return None
    answered = [(_name(kept), answer, outcome(answer)) for kept, answer in orders]
    told = [(name, sentence) for name, _answer, sentence in answered if sentence]
    if not told:
        return None
    went = sum(1 for _name_, answer, _sentence in answered if answer[0])
    lead = f"{went} of {len(answered)} approved {'order' if len(answered) == 1 else 'orders'} went out."
    # One that waits on begins with "this order", so it is named first whatever follows.
    lines = [
        sentence
        if not name or (name in sentence and not sentence.startswith(_WAITS_ON[:-1]))
        else f"{name}: {sentence}"
        for name, sentence in told[:NAMED_AT_MOST]
    ]
    more = len(told) - len(lines)
    if more:
        lines.append(f"{more} more did not go as asked: look at Orders.")
    return " ".join([lead, *lines])
