"""Whether this account's orders may be sent at once (Auto), or wait for the owner's approval.

OpenAlgo holds an order in the Action Center in Semi-Auto mode at its API door
(``services.order_router_service.hold_for_approval``). The order features here call the services
behind that door, so they ask the same question themselves, through the one function every order
path asks it through (``order_mode_for_api_key``): once before anything is sent, and again right
before each order or cancel, because the owner can switch the mode in between.

Only a mode that was read and is Auto lets an order go. A mode that could not be read is never
taken for Auto: the owner may have asked to approve every order.
"""

from __future__ import annotations

from utils.logging import get_logger

logger = get_logger(__name__)

#: Why nothing may be sent at once.
SEMI_AUTO, UNREAD = "semi_auto", "mode_unread"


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
