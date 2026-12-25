"""Whether this account's orders may be sent at once (Auto), or wait for the owner's approval.

OpenAlgo holds an order in the Action Center in Semi-Auto mode at its API door
(``services.order_router_service.hold_for_approval``). The order features here call the services
behind that door, so they ask the same question themselves, through the one function every order
path asks it through (``order_mode_for_api_key``): once before anything is sent, and again right
before each order or cancel, because the owner can switch the mode in between.

Only a mode that was read and is Auto lets an order go. A mode that could not be read is never
taken for Auto: the owner may have asked to approve every order.

An exit the app sends by API key (Quick order's Exit half, through the scalping terminal's
reducing close) meets that door too. An exit that waits for a tap is no exit, and one approved
later goes at the size of the moment it was pressed, outside the one-at-a-time rule
(``exit_guard``): ``exit_refusal`` says so in words before anything is queued.
"""

from __future__ import annotations

from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)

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
