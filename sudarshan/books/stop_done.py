"""Whether the close of a scalping stop was done, once Upstox has taken it (M6.9, E23, v0.30.0).

Upstox answers an order with its number before the exchange has it, and can refuse it a moment later. A
market order can also end with a part of it filled, or rest at its protected price. The watch let go of the
stop with that answer, so in each of these the position stayed open with nothing looking after it: only the
order's own message said so.

So in Live a stop stays set after its close has gone out whole, until Upstox's order book says what became
of the orders it went out as (``became``):

- **every one complete**: the stop is done;
- **ended, and not all of it filled** (rejected, cancelled, a part filled): what is held now is read, as at
  any hit. Nothing, or the other side: the stop is done. Still held: it stays set, he is told at once and
  why, and the next price past it tries again, for what is left then;
- **still working, or not to be read**: it is looked at again, a second after the answer, then after 2, 5
  and 10, then every ten. He is told after about ten seconds. The watch makes no other try of that stop
  meanwhile, and ``surface_exits.exit_once`` would refuse one.

An order that the book does not list is waited for as long as every hold waits for one
(``exit_guard.EXIT_HOLD_UNCONFIRMED_S``); after that it never arrived, and what is held decides.

A look is one read of the order book, cut off after a few seconds. The sandbox's orders end as they are
placed, and the order book of a broker other than Upstox is not read here: there a stop ends with the answer
of its close, as before. When the app stops while a close is looked after, its stop is still set: the watch
takes it up at the next start, and its next hit reads both books.

Nothing here places an order, and nothing here is asked on the feed's thread.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from sudarshan.books import exit_guard, expected_mode, scalp_stops, stop_told, surface_exits
from sudarshan.books.surface_exits import Answer
from utils.logging import get_logger

logger = get_logger(__name__)

#: When it is looked at, in seconds from Upstox's answer, and how often after the last of these.
LOOKS_S = (1.0, 2.0, 5.0, 10.0)
EVERY_S = 10.0

#: What Upstox's order book says of a close: all of it filled; ended with less; an order of it works
#: still; the book was not read, or does not list each of them.
DONE, UNDONE, WORKS, NOT_SEEN = "done", "undone", "works", "not_seen"


@dataclass(frozen=True)
class Close:
    """A close that went out whole: the orders Upstox named for it, and what it was."""

    orders: tuple[str, ...]
    action: str
    quantity: int

    @property
    def words(self) -> str:
        return f"{self.action.lower()} {self.quantity}"


def looked_after(
    state: dict[str, Any], answer: Answer, action: str, quantity: int, api_key: str
) -> Close | None:
    """The close to look after, from the answer to it; None when the answer itself ends the stop, or
    leaves it set (``scalp_stops.lets_go``)."""
    if scalp_stops.mode_of(state) != expected_mode.LIVE:
        return None
    if not (surface_exits.placed_whole(answer) and scalp_stops.lets_go(answer)):
        return None
    _token, broker = surface_exits._session(api_key, None, None)
    if broker and broker.lower() != "upstox":
        return None
    sent = answer[1].get("sent_quantity") or quantity
    return Close(surface_exits.order_ids(answer), action, int(sent))


def became(orders: Iterable[str], statuses: dict[str, str] | None) -> str:
    """What the order book says of the orders of one close. No I/O."""
    if statuses is None:
        return NOT_SEEN
    seen = [statuses.get(each) for each in orders]
    if any(each is not None and each not in exit_guard.FINAL_STATUSES for each in seen):
        return WORKS
    if None in seen:
        return NOT_SEEN
    return DONE if all(each == "complete" for each in seen) else UNDONE


def until_done(
    state: dict[str, Any],
    close: Close,
    api_key: str,
    hit: stop_told.Hit,
    still_set: Callable[[], bool],
    stops: Callable[[float], bool],
) -> str | None:
    """Look after a close that went out until it is known what became of it.

    Args:
        still_set: Whether this very stop is still the one set.
        stops: Waits that many seconds; True when the app stops meanwhile.

    Returns:
        None when the stop is done, or not set any more; else, in one word or sentence that stays the
        same from try to try, why it stays set (``scalp_stops.why_not``).
    """
    read = surface_exits.statuses_reader(api_key)
    began, looks, at = time.monotonic(), iter(LOOKS_S), 0.0
    while True:
        at = next(looks, at + EVERY_S)
        if stops(max(0.0, began + at - time.monotonic())):
            return "the app stopped"
        if not still_set():
            return None
        book = read()
        found = became(close.orders, book)
        lasted = time.monotonic() - began
        if found == NOT_SEEN and book is not None and lasted > exit_guard.EXIT_HOLD_UNCONFIRMED_S:
            found = UNDONE
        if found == DONE:
            hit.done(close.words)
            return None
        if found == UNDONE:
            return _ended(state, close, api_key, hit, book)
        if lasted > exit_guard.EXIT_HOLD_KEPT_AT_MOST_S:
            return found  # its day is over, and no order outlives it
        hit.not_done_yet(close.words, found == WORKS)


def _ended(
    state: dict[str, Any],
    close: Close,
    api_key: str,
    hit: stop_told.Hit,
    statuses: dict[str, str] | None,
) -> str | None:
    """Its orders ended with less than all of it filled: what is held now decides, as at any hit."""
    book = scalp_stops.held_now(state, api_key, lambda: None)
    if book.held == 0:
        hit.nothing_held(book)
        return None
    if book.held is not None and scalp_stops.other_side(state, book.held):
        hit.other_side(book.held)
        return None
    seen = {each: (statuses or {}).get(each) for each in close.orders}
    ended = next((each for each in ("rejected", "cancelled") if each in seen.values()), "")
    words = statuses.said_of if isinstance(statuses, exit_guard.OrderBook) else lambda _order: ""
    refused = [each for each, status in seen.items() if status == "rejected"]
    said = next(filter(None, map(words, refused)), "")
    logger.warning(
        "Scalping close of %s ended undone (%s): %s held",
        state["symbol"],
        ", ".join(f"{each} {status}" for each, status in seen.items()),
        "it is not known what is" if book.held is None else book.held,
    )
    hit.undone(close.words, close.quantity, ended, said, book.held)
    return f"{ended or 'not listed'} after it was taken: {scalp_stops.without_figures(said)}"
