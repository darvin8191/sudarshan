"""An order of an outside program that did not go in Live is told on Telegram (M6.8, E62).

TradingView, a Flow, a sheet or a script sends an order with the API key alone and hears of a
refusal in the answer, which most of them drop. Only the Log had it: an exit that Upstox refused for
margin, or every alert of a morning on which the app was not logged in to Upstox, was told to nobody.

The app's own pages name the mode an order was decided in (``expected_mode.named``) and show its
answer themselves; an order sent with the broker login at hand (the strategy module, the automation,
the scalping page) has a teller of its own; and a leg of an options order comes with no event of its
own, because the whole of it is told once. So what is told here is a refusal in "Case 1" of the
order services, when nothing named the mode. Nothing here sends, sizes or holds back an order, and
the answer is not changed.

The same refusal of the same order is told once in five minutes: a script that repeats it every
second would hold up the fills and the stops that go the same way.
"""

from __future__ import annotations

import re
from typing import Any

from sudarshan.books import expected_mode
from sudarshan.books.exit_guard import position_of, trader_name
from sudarshan.books.sandbox_words import ORDER_NOT_CONFIRMED
from utils.logging import get_logger
from utils.thread_safe_cache import LockedTTLCache

logger = get_logger(__name__)

#: On a failure event's answer: it may have gone, and its alert says so (services/alerts/router.py,
#: telegram_words._unplaced). An answer marked ``nothing_sent`` did not go.
MAY_HAVE_GONE = "may_have_gone"
#: What a sender is answered when there is no broker login, whether or not its key is right.
_NO_LOGIN = "Invalid openalgo apikey"
NOT_LOGGED_IN = "The app is not logged in to Upstox, so {what} was not sent. Log in to Upstox."

SAME_AGAIN_S = 300.0
_told = LockedTTLCache(maxsize=500, ttl=SAME_AGAIN_S)
#: What an order is known by there: what it asks for, not its price or its quantity.
_ASKED = (
    "strategy", "underlying", "expiry_date", "offset", "option_type",
    "exchange", "symbol", "product", "action", "position_size",
)  # fmt: skip
_FIGURES = re.compile(r"\d[\d.,]*")
#: The two sentences an answer has when it knows itself that the order may have gone.
_SAYS_SO = ("may have been placed", "may have gone through")

Answer = tuple[bool, dict[str, Any], int]


def unheard(order: dict[str, Any], emit_event: bool = True) -> str:
    """What ``order`` is known by when a refusal of it would be told to nobody, and "" when somebody
    tells it: a page that named the mode, or the whole that this order is a leg of."""
    if not emit_event or expected_mode.named():
        return ""
    rows = order.get("orders") or order.get("legs")
    parts = [order, *(rows if isinstance(rows, list) else ())]
    return "|".join(
        str(part.get(each, "")) for part in parts if isinstance(part, dict) for each in _ASKED
    )


def _again(tell: str, words: str, unsure: bool) -> bool:
    """Whether this refusal of this order was told in the last five minutes; if not, it is now."""
    mine = object()
    return _told.setdefault((tell, _FIGURES.sub("#", words), unsure), mine) is not mine


def broke(res: Any) -> bool:
    """Whether a broker's answer that is no success may have placed the order all the same: a 5xx,
    as ``surface_exits.refused`` reads it. A 4xx, or no answer object at all, sent nothing."""
    status = getattr(res, "status", None)
    return isinstance(status, int) and status >= 500


def marked(
    answer: dict[str, Any], tell: str, unsure: bool = False, heard: bool = False
) -> dict[str, Any]:
    """``answer`` as its failure event carries it: with the mark its alert is raised by, if it is
    to be told. ``unsure``: the broker's reply was lost or broke off, so it may have gone; then the
    alert says that, and not "Failed to place order". ``heard``: a guard refused it, which is told
    each time, whoever sent it (M5.13)."""
    if heard:
        return {**answer, "nothing_sent": True}
    said = str(answer.get("message") or "")
    if not tell or _again(tell, said, unsure):
        return answer
    if not unsure:
        return {**answer, "nothing_sent": True}
    words = said if any(each in said for each in _SAYS_SO) else ORDER_NOT_CONFIRMED
    return {**answer, "message": words, "not_confirmed": True, MAY_HAVE_GONE: True}


def _what(api_type: str, order: dict[str, Any]) -> str:
    """What was not sent, for a refusal that names nothing itself."""
    if api_type != "closeposition":
        return "the order"  # the alert's own lines name it
    if not order.get("symbol"):
        return "Exit all"
    place = position_of(order.get("exchange"), order["symbol"], order.get("product"))
    return f"the exit of {trader_name(place)}"


def never_sent(answer: Answer, api_type: str, order: dict[str, Any], api_key: str) -> Answer:
    """``answer``, the refusal of an order before anything was sent, for which no event is raised:
    there is no broker login, or the option it asks for cannot be found. In Live he is told, when
    nobody else would be; a key that is nobody's raises nothing, as before."""
    from database.auth_db import verify_api_key
    from database.settings_db import get_analyze_mode
    from events import OrderFailedEvent, PositionClosedEvent
    from utils.event_bus import bus

    try:
        tell = unheard(order)
        if not tell or get_analyze_mode() or not verify_api_key(api_key):
            return answer
        words = str(answer[1].get("message") or "")
        if _NO_LOGIN in words:  # an options order's is "Failed to fetch LTP for NIFTY. ..."
            words = NOT_LOGGED_IN.format(what=_what(api_type, order))
        said = marked({"status": "error", "message": words}, tell)
        if "nothing_sent" not in said:
            return answer
        named = {
            "mode": "live",
            "api_type": api_type,
            "request_data": {key: v for key, v in order.items() if key != "apikey"},
            "response_data": said,
            "api_key": api_key,
            "symbol": str(order.get("symbol") or ""),
            "exchange": str(order.get("exchange") or ""),
        }
        if api_type == "closeposition":
            bus.publish(PositionClosedEvent(message=words, **named))
        else:
            bus.publish(OrderFailedEvent(error_message=words, **named))
    except Exception:
        logger.exception("An outside order that was never sent could not be told")
    return answer
