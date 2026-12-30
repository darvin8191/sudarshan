"""An order of an outside program that did not go in Live is told on Telegram (M6.8, E62).

TradingView, a Flow, a sheet or a script sends an order with the API key alone and hears of a
refusal in the answer, which most of them drop. Only the Log had it: an exit that Upstox refused for
margin, or every alert of a morning on which the app was not logged in to Upstox, was told to nobody.

The app's own pages name the mode an order was decided in (``expected_mode.named``) and show its
answer themselves; an order sent with the broker login at hand (the strategy module, the automation,
the scalping page) has a teller of its own; and a leg of an options order comes with no event of its
own, because the whole of it is told once. So what is told here is a refusal in "Case 1" of the two
order services, when nothing named the mode. Nothing here sends, sizes or holds back an order, and
the answer is not changed.
"""

from __future__ import annotations

from typing import Any

from sudarshan.books import expected_mode
from utils.logging import get_logger

logger = get_logger(__name__)

#: On a failure event's answer: it may have gone, and its alert says so (services/alerts/router.py,
#: telegram_words._unplaced). An answer marked ``nothing_sent`` did not go.
MAY_HAVE_GONE = "may_have_gone"
NOT_LOGGED_IN = "The app is not logged in to Upstox, so the order was not sent. Log in to Upstox."

Answer = tuple[bool, dict[str, Any], int]


def nobody_hears(emit_event: bool = True) -> bool:
    """Whether a refusal of this request's order would be told to nobody."""
    return emit_event and not expected_mode.named()


def marked(answer: dict[str, Any], tell: bool, unsure: bool = False) -> dict[str, Any]:
    """``answer`` as its failure event carries it: with the mark its alert is raised by, if it is
    to be told. ``unsure``: the broker's reply was lost, so it may have gone."""
    if not tell:
        return answer
    if unsure:
        return {**answer, "not_confirmed": True, MAY_HAVE_GONE: True}
    return {**answer, "nothing_sent": True}


def not_logged_in(answer: Answer, api_type: str, order: dict[str, Any], api_key: str) -> Answer:
    """``answer``, the refusal of an order for which there is no broker login. When the key is the
    owner's, the login is what is missing, and in Live he is told; a key that is nobody's raises
    nothing, as before."""
    from database.auth_db import verify_api_key
    from database.settings_db import get_analyze_mode
    from events import OrderFailedEvent
    from utils.event_bus import bus

    try:
        if nobody_hears() and verify_api_key(api_key) and not get_analyze_mode():
            said = {"status": "error", "message": NOT_LOGGED_IN}
            bus.publish(
                OrderFailedEvent(
                    mode="live",
                    api_type=api_type,
                    request_data={key: v for key, v in order.items() if key != "apikey"},
                    response_data=marked(said, True),
                    api_key=api_key,
                    symbol=order.get("symbol", ""),
                    exchange=order.get("exchange", ""),
                    error_message=NOT_LOGGED_IN,
                )
            )
    except Exception:
        logger.exception("An outside order without a broker login could not be told")
    return answer
