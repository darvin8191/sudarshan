"""The scalping terminal's stops while every order waits for approval (Semi-Auto; M6.9, v0.29.0).

The server watches the stop, the target and the trail the terminal sets on a position, and closes it
when one is hit (``services/scalping_risk_monitor_service.py``). That close goes by API key, so in
Semi-Auto it waits in the Action Center like any order that does, and the watch ends with it: until the
owner approves, the position is open and the terminal no longer looks after it.

- **Words, by themselves.** ``closes_wait`` lets the terminal say it beside its stops before one is hit.
  ``tell_if_it_waits`` tells the owner the moment it happens: on Telegram, by the path the risk guard's
  messages take, and on every open screen, by the event the terminal's stops have.
- **``SUDARSHAN_SCALP_STOP_AT_ONCE``** (``order_flags``; it ships off). In the book its stage covers the
  close goes at once, as his own Exit does: with his broker login, so the door that keeps an order for
  approval is not asked. Everything after that is what such a close takes in Auto: the claim, both of
  Upstox's books, the hold, and the next try when it was refused or not answered.

**In every order mode, a stop is let go only when the book says that nothing is held, or its close went
out or waits.** What is held is read from the book of the mode the stop was set in, as the close itself is
sized (``held_now``). A book that could not be read is not a flat position: the stop stays set and is tried
again with the next price, three seconds on.

A close goes in the mode its stop was set in, or not at all (``close``). The app can be switched between
the tick that hit the stop and the order, and what the watch read of the position is one book's. Nor does
it go for a stop he removed or changed while the books were read: the watch asks as the order leaves, and
lets go of that very stop only, never of one he has set instead (``scalping_db.same_stop``).
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import replace
from typing import Any

from sudarshan.books import approval, exit_guard, expected_mode, order_flags, surface_exits
from sudarshan.books.surface_exits import Answer, Book
from utils.logging import get_logger

logger = get_logger(__name__)

#: The event the terminal's stops have already; ``waits`` in it is the sentence for the screen.
STOP_EVENT = "scalping_sl_update"
NO_LOGIN = "The app is not logged in to Upstox, so the close of a stop was not sent. Log in again."
#: What ``/scalping/api/sl`` answers when the stops could not be read, or one could not be removed.
NOT_READ = "Your stops could not be read just now. Reload the page to look again."
NOT_REMOVED = "The stop could not be removed just now. It is still set. Remove it again."
#: Marks the answer of a close that was not sent because its stop is not set any more.
_NOT_SET = "stop_not_set"


def goes_at_once(mode: object) -> bool:
    """Whether the close of a stop set in ``mode`` ("live" or "analyze") asks for no approval."""
    book = order_flags.LIVE_BOOK if mode == expected_mode.LIVE else order_flags.SANDBOX_BOOK
    return order_flags.covers(order_flags.SCALP_STOP_AT_ONCE, book)


def closes_wait(api_key: str | None, mode: str) -> dict[str, str]:
    """What the terminal's page is told beside its stops: ``{"closes_wait": why}`` while a close would
    wait for approval (``approval.SEMI_AUTO``), or is not sent until the app can read whether it has to
    (``approval.UNREAD``); empty when it goes at once."""
    if not api_key or goes_at_once(mode):
        return {}
    why = approval.why_not_at_once(api_key)
    return {"closes_wait": why} if why else {}


def _mode_of(state: dict[str, Any]) -> str:
    """The mode a stop was set in; the sandbox's for one that does not say, as the table has it."""
    return str(state.get("mode") or expected_mode.ANALYZE)


def _position(state: dict[str, Any]) -> exit_guard.Position:
    return exit_guard.position_of(state["exchange"], state["symbol"], state["product"])


def held_now(state: dict[str, Any], api_key: str, positions: Callable[[], int | None]) -> Book:
    """What is held of the position a stop is set on, in the book of the mode it was set in.

    Upstox's positions with the order book's fills, as the close is sized under its claim a moment
    later, each read cut off after a few seconds: a position opened a moment ago is held before the
    positions list it. ``held`` None: it cannot be told now, which is never "nothing is held".

    Args:
        positions: The held quantity from the positions alone, None when they could not be read: for
            a broker whose books are not read here.
    """
    from sudarshan.books import compared
    from sudarshan.guard import readers

    position = _position(state)
    side = "BUY" if str(state.get("side") or "").upper() == "SELL" else "SELL"
    if _mode_of(state) != expected_mode.LIVE:
        return compared.sandbox_book(api_key, position, side)
    with readers.limited():
        book = surface_exits.book_reader(api_key)(*position, side)
        if not book.sized:
            held = positions()
            return Book(held=held, positions_read=held is not None)
    return replace(book, held=0) if book.held is None and book.closed_out else book


def close(
    state: dict[str, Any],
    action: str,
    quantity: int,
    api_key: str,
    still_set: Callable[[], bool] = lambda: True,
) -> Answer:
    """Send the close of a stop that was hit, for what its watch found held.

    Args:
        still_set: Whether this very stop is still the one set, asked as the order leaves.

    Returns:
        The answer of the terminal's own close (``blueprints/scalping._reducing_exit``), or one that
        ``not_set_any_more`` knows. A refusal leaves the stop set, and the watch tries again.
    """
    from blueprints.scalping import _reducing_exit
    from sudarshan.guard import readers

    def not_now() -> Answer | None:
        if still_set():
            return None
        said = "The stop was removed or changed, so nothing was sent."
        return (
            False,
            {"status": "error", "message": said, "nothing_sent": True, _NOT_SET: True},
            409,
        )

    mode = _mode_of(state)
    token = broker = None
    if goes_at_once(mode):
        from database.auth_db import get_auth_token_broker

        token, broker = get_auth_token_broker(api_key)
        if not token or not broker:  # by API key alone it would wait for approval after all
            return False, {"status": "error", "message": NO_LOGIN, "nothing_sent": True}, 403
    where = state["symbol"], state["exchange"], state["product"]
    # In Live the books it reads under its claim are cut off too: his own Exit waits for that claim.
    in_time = readers.limited() if mode == expected_mode.LIVE else nullcontext()
    with expected_mode.expecting(mode), in_time:
        return _reducing_exit(*where, action, quantity, token, broker, api_key, not_now)


def not_set_any_more(answer: Answer) -> bool:
    """Whether nothing was sent because the stop was removed or changed meanwhile."""
    return isinstance(answer[1], dict) and answer[1].get(_NOT_SET) is True


def lets_go(answer: Answer) -> bool:
    """Whether the stop is done with this answer of its close: all of it went out, it waits for approval,
    or the books read as it was sized say that nothing is held any more. A close above the freeze
    quantity goes as several orders: with one refused, or not answered, the stop stays, and what is left
    goes with the next try, for what the book says is held then."""
    if approval.waits(answer) or surface_exits.went_whole(answer):
        return True
    _ok, response, status = answer
    return surface_exits.held(response, status) and response.get("why") == surface_exits.NO_POSITION


def mode_switched() -> None:
    """The app was switched between Live and Analyze: the watch, where it runs, takes up the stops of
    the mode it is in now. It is told of a stop saved or removed only, so after a switch and back one
    was shown as set and watched by nobody."""
    service = sys.modules.get("services.scalping_risk_monitor_service")
    if service is not None:
        service.notify_sl_changed()


def _what(state: dict[str, Any], reason: str | None) -> tuple[str, str]:
    """What was hit, and the words for it."""
    if reason == "target":
        return "target", "was reached"
    trails = state.get("trailing_enabled") and state.get("current_sl") != state.get("initial_sl")
    return "trailing stop" if trails else "stop", "was hit"


def waits_words(
    state: dict[str, Any], reason: str | None, action: str, quantity: int, price: float, at: float
) -> str:
    """What the owner reads when a close started to wait: what was hit, at which price and when, that
    nothing has gone out, and how to be out."""
    what, happened = _what(state, reason)
    exchange, symbol, product = state["exchange"], state["symbol"], state["product"]
    name = exit_guard.trader_name((exchange, symbol, product))
    figure = f"{price:.4f}" if exchange in ("CDS", "BCD") else f"{price:.2f}"
    where = "" if state.get("mode") == expected_mode.LIVE else "Sandbox: "
    return (
        f"{where}{'your' if where else 'Your'} {what} on {name} as {product} {happened} at {figure} "
        f"({exit_guard.clock(at)}). Semi-Auto is on, so its close, {action.lower()} {quantity}, waits "
        "for your approval in the Action Center. Nothing has gone out yet, and the scalping terminal "
        "no longer watches this position. Approve it there, or use Exit in Positions to be out now."
    )


def tell_if_it_waits(
    state: dict[str, Any],
    reason: str | None,
    action: str,
    quantity: int,
    price: float,
    answer: Answer,
) -> None:
    """Tell the owner at once when ``answer`` says that the close of a stop waits for his approval.
    Never raises: the close is kept, whatever becomes of the words."""
    if not approval.waits(answer):
        return
    try:
        from extensions import emit_from_any_thread
        from sudarshan.guard import gate

        kept_for = answer[1].get("sent_quantity") or quantity
        said = waits_words(state, reason, action, kept_for, price, time.time())
        where = {name: state[name] for name in ("symbol", "exchange", "product")}
        gate._tell_owner(said)
        emit_from_any_thread(STOP_EVENT, {**where, "cleared": True, "waits": said})
    except Exception:
        logger.exception("The owner could not be told that the close of a stop waits for approval")
