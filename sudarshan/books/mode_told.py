"""Every open page is told when the app goes from Live to Analyze or back (E53, v0.30.0).

The mode is the app's, not a page's. A switch on the phone left the laptop's page with its old
banner until it was loaded again, came back into view, or had an order refused for it
(``expected_mode.py``). Upstream tells the pages of a switch made in Telegram alone
(``app_mode_changed``, services/telegram_bot_service.py), and no page listened. The same event now
follows every switch, and the app's pages take it up (frontend/src/hooks/useSocket.ts).

Only the owner's own signed-in pages hold a Socket.IO connection (extensions.py, SIO1).
"""

from utils.logging import get_logger

logger = get_logger(__name__)

EVENT = "app_mode_changed"


def tell_pages() -> None:
    """Say which mode the app is in now, after a switch. Never raises: the switch itself is done.

    Read and sent under the lock every switch holds, so that of two made at once the later one is
    also told last.
    """
    try:
        from extensions import emit_from_any_thread
        from services.analyzer_service import get_analyze_mode, mode_transition

        with mode_transition():
            emit_from_any_thread(EVENT, {"analyze_mode": bool(get_analyze_mode())})
    except Exception:
        logger.exception("The open pages could not be told of the switch of mode")
