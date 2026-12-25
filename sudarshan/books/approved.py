"""What becomes of an order that waited in the Action Center once the owner approves it (D22, M6.9,
v0.28.0).

**A close goes at what is held now** (``close``). The scalping terminal's Close, Close all and stop
wait in Semi-Auto as a plain order for what was held as they were pressed. Approved after an Exit, a
second Close or a stop had already closed the position, that order opened one the other way round,
outside the one-at-a-time rule every exit is under. Kept as a close (``kept.a_close``), it is approved
into the claim every exit takes (``exit_guard``), and both books are read under it: less is held,
only that goes; nothing, or the other side, and nothing goes; the books cannot say, and nothing goes
and the page sends the owner to Exit in Positions, which sizes itself. Never more than was asked. An
approval is one attempt: whatever came of it, the row in the Action Center ends (``left``), and
the claim is let go with it. So the books are read for each approval, never for a close before it: a
refusal the scalping terminal or a strategy got a moment ago is not its answer (``fresh``).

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
from typing import Any

from sudarshan.books import exit_guard, expected_mode, surface_exits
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
#: What a smart order to size 0 (an alert's exit) answers from flat, with a 500 and no mark: it sent
#: nothing (``broker/upstox/api/order_api.place_smartorder_api``).
_NOTHING_TO_EXIT = "No open position found. Not placing exit order."
#: The same for a market order open in the sandbox, which is no order at Upstox.
_ON_ITS_WAY = "An exit for {0} is already on its way. Check Orders."

#: Approve all names this many of the orders that did not go as asked; the page lists every one.
NAMED_AT_MOST = 3


def close(kind: str, order: dict[str, Any], api_key: str, auth_token: str, broker: str) -> Answer:
    """Send a close that waited for approval, at what is held now and never more than it asked.

    Args:
        kind: ``placeorder``, or ``splitorder`` for one larger than an order may be.
        order: The order as it was kept, without the app's note; its quantity is made smaller here
            when less is held.
        api_key, auth_token, broker: The owner's session, as the order's service takes it.

    Returns:
        The service's own answer, with ``sent_quantity`` and ``asked_quantity`` when it was made
        smaller; or a refusal (424, ``nothing_sent``) without calling it.
    """
    from database.settings_db import get_analyze_mode

    analyze = get_analyze_mode()
    switched = expected_mode.refusal(analyze)
    if switched:  # before any book is read; the service asks again on the read that picks its pipe
        return switched
    asked = int(order["quantity"])

    def resize(held: int) -> None:
        order["quantity"] = held

    def send() -> Answer:
        if kind == "splitorder":
            from services.split_order_service import split_order

            return split_order(
                split_data=order, api_key=api_key, auth_token=auth_token, broker=broker
            )
        from services.place_order_service import place_order

        return place_order(order_data=order, api_key=api_key, auth_token=auth_token, broker=broker)

    where = (order.get("exchange"), order.get("symbol"), order.get("product"))
    listed = True
    if analyze:
        answer = _in_the_sandbox(where, order.get("action"), asked, send, resize, api_key)
    else:
        reader = surface_exits.book_reader(api_key, auth_token, broker)

        def read(*of: object) -> Book:
            nonlocal listed
            book = reader(*of)
            listed = book.listed
            return book

        answer = surface_exits.exit_once(
            "live",
            *where,
            send,
            side=order.get("action"),
            quantity=asked,
            read_book=read,
            resize=resize,
            fresh=True,  # its answer ends the row: never what a close before it was told
            # Another close may still wait here, or a stop may be set: a refusal that sends him to
            # the Upstox app says to close there with a market order, so that both cannot fill.
            tries_again=True,
        )
    return _ended_as(exit_guard.position_of(*where), asked, answer, listed)


def _in_the_sandbox(
    where: tuple, side: object, asked: int, send: Callable, resize: Callable, api_key: str
) -> Answer:
    """``surface_exits.exit_once`` for the sandbox, which it leaves alone: the claim the app's Exit
    takes there too, and the sandbox's own books. They show an exit the moment it is placed, so no
    hold is noted after it."""
    position = exit_guard.position_of(*where)
    with exit_guard.EXITS.one("sandbox", position) as busy:
        if busy:
            return surface_exits.held_answer(busy, why=surface_exits.BUSY)
        book = _sandbox_book(api_key, position, side)
        quantity, refusal = surface_exits.sized(position, side, asked, book)
        if refusal is not None:
            said, status, why = refusal
            if why == WORKING:  # in the sandbox, not at Upstox
                said = _ON_ITS_WAY.format(exit_guard.trader_name(position))
            return surface_exits.held_answer(said, status, why)
        if quantity == asked:
            return send()
        resize(quantity)
        ok, response, status = send()
        return ok, ({**response, "sent_quantity": quantity} if ok else response), status


def _sandbox_book(api_key: str, position: exit_guard.Position, side: object) -> Book:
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


def _ended_as(
    position: exit_guard.Position, asked: int, answer: Answer, listed: bool = True
) -> Answer:
    """``answer`` as the approval ends with it: a close that sent nothing in this page's words, one
    whose answer never came as not confirmed, a smaller one with what was asked. ``listed``: whether
    Upstox's positions show the contract at all (``Book.listed``)."""
    ok, response, status = answer
    if ok:
        smaller = isinstance(response, dict) and response.get("sent_quantity")
        return (ok, {**response, "asked_quantity": asked}, status) if smaller else answer
    if not surface_exits.held(response, status):
        return surface_exits.not_confirmed(answer)
    why = response.get("why")
    ours = _NOT_LISTED if why == UNCONFIRMED and not listed else _NOTHING_SENT.get(why)
    if ours:
        name = exit_guard.trader_name(position)
        response = {**response, "message": ours.format(name, position[2])}
    # Not 409: the approve routes read that as "another request is sending this very order".
    return False, response, 424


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


def outcome(answer: Answer) -> str | None:
    """What there is to say of one approved order: None when all of it went out."""
    ok, response, _status = answer
    body = response if isinstance(response, dict) else {}
    if ok:
        parts = _parts(body)
        missing = [part for part in parts if not _went(part)]
        if not missing and body.get("asked_quantity"):
            sent, asked = body["sent_quantity"], body["asked_quantity"]
            return f"Approved. Only {sent} of the {asked} was still held, so {sent} went out."
        if not missing:
            return None
        why = _ended(missing[0].get("message") or missing[0].get("error"))
        went = len(parts) - len(missing)
        if any(part.get("message") == UNANSWERED_ORDER_MESSAGE for part in missing):
            return (
                f"Approved. {went} of its {len(parts)} orders went out; the rest are not confirmed and "
                "may have gone through. Check Orders before you place any of them again."
            )
        return f"Approved, but only {went} of its {len(parts)} orders were placed. {why}".strip()
    if body.get("message") == _NO_LOGIN_ANSWER:
        return NO_LOGIN
    if body.get("message") == _NOTHING_TO_EXIT:
        return "Approved, but nothing was sent. No open position was found."
    if body.get(surface_exits.HELD) is True:
        return f"Approved, but nothing was sent. {_ended(body.get('message'))}"
    if surface_exits.refused(answer):
        return (
            f"The order was approved, but it was not placed. {_ended(body.get('message'))}".strip()
        )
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
    lines = [
        sentence if not name or name in sentence else f"{name}: {sentence}"
        for name, sentence in told[:NAMED_AT_MOST]
    ]
    more = len(told) - len(lines)
    if more:
        lines.append(f"{more} more did not go as asked: look at Orders.")
    return " ".join([lead, *lines])
