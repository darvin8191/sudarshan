"""What becomes of the close of a scalping stop once Upstox has taken it (M6.9, E23, v0.30.0).

Upstox answers an order with its number before the exchange has it, and can reject it a moment later. The
stop is let go of with that answer, as before: one set for his next position acts at once, and an order
that he cancels is not sent again. But a close rejected after that answer left the position open with
nothing looking after it, and only the order's own message said so.

So in Live the worker that sent the close looks after it, until Upstox's order book says what became of the
orders it went out as (``became``):

- **every one complete**: nothing more to do.
- **rejected**, or not in the book after ``exit_guard.EXIT_HOLD_UNCONFIRMED_S``, so it never arrived: what is
  held now is read, as at any hit. Still held: the stop is **set again** as it was, its trail where it stood
  last, and he is told at once and why. The next price past it tries again, for what is held then, at the
  pace of any stop whose close does not go (``scalp_stops.Pace``). Not when he has gone on himself since it
  was hit: he has removed it or set another there (``scalp_stops.ACTS``), or has opened the contract further
  or anew, so that what is held may be another position than the one the stop was for.
- **cancelled**, all of it or what was left of it: by him, or by his broker or the exchange. The stop is not
  set again. He may be getting out another way, and a second order beside his would turn the position.
- **ended without the stop set again**: he is told at once that nothing looks after what is still held, or
  that the stop he has set there since does. One for the other side does not (``scalp_stops.other_side``).
- **still working, or not to be read**: he is told after about ten seconds, and it is looked at again.

A look is one read of the order book, cut off after a few seconds: 1, 2, 5 and 10 seconds after the answer,
then every ten. The sandbox's orders end as they are placed, and the order book of a broker other than
Upstox is not read here: nothing is looked after there. When the app stops, nothing is either, and the
order's own message is what he has, as before v0.30.0.

Nothing here places an order or takes a claim, and nothing here is asked on the feed's thread.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from sudarshan.books import exit_guard, expected_mode, scalp_stops, surface_exits
from sudarshan.books.surface_exits import Answer, Book
from utils.logging import get_logger

if TYPE_CHECKING:  # it reads this module's words
    from sudarshan.books.stop_told import Hit

logger = get_logger(__name__)

#: When it is looked at, in seconds from Upstox's answer, and how often after the last of these.
LOOKS_S = (1.0, 2.0, 5.0, 10.0)
EVERY_S = 10.0

#: What Upstox's order book says of a close: all of it filled; an order of it was rejected, or cancelled,
#: and none works any more; one works still; one works and another was rejected; the book does not list
#: each of them; the book was not read.
DONE, REJECTED, CANCELLED = "done", "rejected", "cancelled"
WORKS, WORKS_IN_PART, NOT_LISTED, NOT_READ = "works", "works_in_part", "not_listed", "not_read"
#: It never arrived: not listed for longer than any order may be.
NEVER_CAME = "never_came"

#: What looks after a position whose close ended undone: this very stop, set again; another one that is
#: set there by now, for the side that is held; nothing.
AGAIN, ANOTHER, NOTHING = "again", "another", "nothing"


@dataclass(frozen=True)
class Close:
    """A close that went out whole: the orders Upstox named for it, and what it was."""

    orders: tuple[str, ...]
    action: str
    quantity: int
    opened: int | None  # what had filled on the other side as the stop was hit (``_opened``)

    @property
    def words(self) -> str:
        return f"{self.action.lower()} {self.quantity}"


def looked_after(
    state: dict[str, Any], book: Book, answer: Answer, action: str, quantity: int, api_key: str
) -> Close | None:
    """The close to look after, from the answer to it; None when that answer says all there is to know, or
    leaves the stop set (``scalp_stops.lets_go``). ``book``: what the watch read as the stop was hit."""
    if scalp_stops.mode_of(state) != expected_mode.LIVE:
        return None
    if not (surface_exits.placed_whole(answer) and scalp_stops.lets_go(answer)):
        return None
    _token, broker = surface_exits._session(api_key, None, None)
    if broker and broker.lower() != "upstox":
        return None
    sent = answer[1].get("sent_quantity") or quantity
    return Close(surface_exits.order_ids(answer), action, int(sent), _opened(state, book.statuses))


def _opened(state: dict[str, Any], statuses: dict[str, str] | None) -> int | None:
    """How much of the contract a stop is set on has filled today on the side that opened its position, in
    any product; None when the order book does not say. More of it later is a new trade of his."""
    if not isinstance(statuses, exit_guard.OrderBook):
        return None
    side = "SELL" if scalp_stops.of_a_short(state) else "BUY"
    return statuses.filled(scalp_stops.position_of(state), side)


def became(orders: Iterable[str], statuses: dict[str, str] | None) -> str:
    """What the order book says of the orders of one close. No I/O. A status nobody knows is no end."""
    if statuses is None:
        return NOT_READ
    seen = [statuses.get(each) for each in orders]
    if any(each is not None and each not in exit_guard.FINAL_STATUSES for each in seen):
        return WORKS_IN_PART if REJECTED in seen else WORKS
    if None in seen:
        return NOT_LISTED
    return next((each for each in (CANCELLED, REJECTED) if each in seen), DONE)


def look_after(
    state: dict[str, Any],
    close: Close,
    api_key: str,
    hit: Hit,
    wait: Callable[[float], bool],
    set_again: Callable[[str], bool],
) -> bool:
    """Look after a close that went out until it is known what became of it.

    Args:
        state: The stop it was for, as it was when it was hit.
        wait: Waits that many seconds; True when the app stops meanwhile.
        set_again: Sets this very stop again, given why its close did not go in words that stay the same
            from try to try; False when he has removed it or set another since, or it cannot be written.

    Returns:
        Whether this very stop is set again.
    """
    read = surface_exits.statuses_reader(api_key)
    began, looks, at = time.monotonic(), iter(LOOKS_S), 0.0
    while True:
        at = next(looks, at + EVERY_S)
        if wait(max(0.0, began + at - time.monotonic())):
            return False
        book = read()
        found, lasted = became(close.orders, book), time.monotonic() - began
        if found == NOT_LISTED and lasted > exit_guard.EXIT_HOLD_UNCONFIRMED_S:
            found = NEVER_CAME
        if found == DONE:
            hit.done(close.words)
            return False
        if found in (REJECTED, CANCELLED, NEVER_CAME):
            return _ended(
                state, close, api_key, hit, found, book if book is not None else {}, set_again
            )
        if lasted > exit_guard.EXIT_HOLD_KEPT_AT_MOST_S:
            return False  # its day is over, and no order outlives it
        no_login = found == NOT_READ and surface_exits._session(api_key, None, None) == (None, None)
        hit.not_done_yet(close.words, found, no_login)


def _ended(
    state: dict[str, Any],
    close: Close,
    api_key: str,
    hit: Hit,
    found: str,
    statuses: dict[str, str],
    set_again: Callable[[str], bool],
) -> bool:
    """Its orders ended with less than all of it filled: what is held now decides, as at any hit."""
    left = scalp_stops.held_now(state, api_key, lambda: None)
    if left.held == 0:
        hit.nothing_held(left)
        return False
    if left.held is not None and scalp_stops.other_side(state, left.held):
        hit.other_side(left.held)
        return False
    seen = {each: statuses.get(each) for each in close.orders}
    words = statuses.said_of if isinstance(statuses, exit_guard.OrderBook) else lambda _order: ""
    refused = [each for each, status in seen.items() if status == REJECTED]
    said = next(filter(None, map(words, refused)), "")
    opened = _opened(state, statuses if left.statuses is None else left.statuses)
    its_own = opened is not None and opened == close.opened  # he has opened nothing there since
    why = f"{found} after it was taken: {scalp_stops.without_figures(said)}"
    if found != CANCELLED and its_own and set_again(why):
        now = AGAIN
    else:
        now = ANOTHER if _another_is_set(state) else NOTHING
    logger.warning(
        "Scalping close of %s ended undone (%s): %s held, looked after by: %s",
        state["symbol"],
        ", ".join(f"{each} {status}" for each, status in seen.items()),
        "it is not known what is" if left.held is None else left.held,
        now,
    )
    hit.undone(close.words, close.quantity, found, said, left.held, now)
    return now == AGAIN


def _another_is_set(state: dict[str, Any]) -> bool:
    """Whether a stop is set by now that looks after what is held where ``state`` was set, in its mode. One
    for the other side sends nothing for it, and is done when it is hit."""
    from database.scalping_db import get_active_sl_states

    rows = get_active_sl_states(mode=scalp_stops.mode_of(state)) or []
    there = [row for row in rows if scalp_stops.position_of(row) == scalp_stops.position_of(state)]
    return any(scalp_stops.of_a_short(row) == scalp_stops.of_a_short(state) for row in there)
