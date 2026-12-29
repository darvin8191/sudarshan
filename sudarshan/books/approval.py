"""Whether this account's orders may be sent at once (Auto), or wait for the owner's approval.

OpenAlgo holds an order in the Action Center in Semi-Auto mode at its API door
(``services.order_router_service.hold_for_approval``). The order features here call the services
behind that door, so they ask the same question themselves, through the one function every order
path asks it through (``order_mode_for_api_key``): once before anything is sent, and again right
before each order or cancel, because the owner can switch the mode in between.

Only a mode that was read and is Auto lets an order go. A mode that could not be read is never
taken for Auto: the owner may have asked to approve every order.

An exit the app sends by API key meets that door too. Quick order's Exit half (through the scalping
terminal's reducing close) goes at once or not at all, because an exit that waits for a tap is no
exit: ``exit_refusal`` says so in words before anything is queued. The terminal's own Close says that
it may wait (``may_wait``), and is sized on what is held when it is approved (``approved.close``).

An order that was kept there all the same is never called sent: ``waits`` tells such an answer, and
``all_wait`` is what the scalping terminal's Close all answers its own page when every close of it
waits (``WAITS_SAID`` for each). The phone reads an answer the same way (``waitsForApproval`` in
``frontend/src/sudarshan/books/sendOutcome.ts``; ``tests/vectors/queued_answers.json``).
"""

from __future__ import annotations

from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)

#: The name Quick order gives its orders (``STRATEGY`` in ``frontend/src/sudarshan/scalp/orders.ts``).
#: Its Exit half goes through the terminal's route and is named after its own screen there too
#: (E31, v0.29.2): Telegram and the journal called it the scalping terminal's.
QUICK_ORDER = "Quick order"

#: Why nothing may be sent at once.
SEMI_AUTO, UNREAD = "semi_auto", "mode_unread"

#: What the owner reads when an exit of the app's own is not sent for it.
EXIT_NOT_AT_ONCE_SAID = {
    SEMI_AUTO: "Semi-Auto is on: this exit would only wait for your approval in the Action "
    "Center, so it was not sent. Use Exit to close the whole position now, or switch to Auto, "
    "then press again.",
    UNREAD: "The app could not read whether your orders wait for your approval, so this exit "
    "was not sent. Use Exit to close the whole position, or press again in a moment.",
}
#: Marks ``exit_refusal``'s answer.
WAITS = "waits_for_approval"


#: What a close that waits says of itself, beside its contract.
WAITS_SAID = "its close waits for your approval in the Action Center; nothing has gone out yet."


def waits(answer: tuple[bool, Any, int] | None) -> bool:
    """Whether an answer says the order waits in the Action Center (``queue_order``, Semi-Auto) and
    named no order: nothing has left this machine."""
    if answer is None:
        return False
    ok, response, _status = answer
    if not ok or not isinstance(response, dict) or response.get("mode") != "semi_auto":
        return False
    return not response.get("orderid") and not any(
        isinstance(part, dict) and part.get("orderid") for part in response.get("results") or []
    )


def all_wait(results: list[dict[str, Any]]) -> dict[str, Any]:
    """A Close all's answer when every close of it waits for approval."""
    many = len(results) != 1
    return {
        "status": "success",
        "mode": "semi_auto",
        "message": (
            f"{len(results)} {'closes wait' if many else 'close waits'} for your approval in the "
            "Action Center. Nothing has gone out yet."
        ),
        "results": results,
    }


def why_not_at_once(api_key: str) -> str | None:
    """None when the account sends its orders at once; else ``SEMI_AUTO`` or ``UNREAD``."""
    from database.order_mode import OrderMode
    from services import order_router_service as router

    try:
        mode = router.order_mode_for_api_key(api_key)
    except Exception:
        logger.exception("Whether orders wait for approval could not be read")
        return UNREAD
    if mode is OrderMode.AUTO:
        return None
    return SEMI_AUTO if mode is OrderMode.SEMI_AUTO else UNREAD


def exit_refusal(api_key: str) -> tuple[bool, dict[str, Any], int] | None:
    """Why an exit sent by API key is not sent now, as ``(False, body, 403)``, or None when the
    account sends its orders at once. Asked before anything is read, claimed or queued."""
    why = why_not_at_once(api_key)
    if why is None:
        return None
    body = {
        "status": "error",
        "message": EXIT_NOT_AT_ONCE_SAID[why],
        "nothing_sent": True,
        WAITS: why,
    }
    return False, body, 403
