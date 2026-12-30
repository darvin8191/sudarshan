"""An order of an outside program that did not go in Live is told on Telegram (M6.8, E62).

TradingView, a Flow, a sheet or a script sends an order with the API key alone and hears of a
refusal in the answer, which most of them drop. Only the Log had it: an exit that Upstox refused for
margin, or every alert of a morning on which the app was not logged in to Upstox, was told to nobody.

The app's own pages name the mode an order was decided in (``expected_mode.named``) and show its
answer themselves; an order sent with the broker login at hand (the strategy module, the automation,
the scalping page) has a teller of its own; and a leg of an options order comes with no event of its
own, because the whole of it is told once. So what is told here is a refusal in "Case 1" of the
order services, when nothing named the mode. Nothing here sends, sizes or holds back an order, and
the answer is not changed: what the alert says stands beside it (``SAY``), and the Log keeps the
broker's own words.

The same refusal of the same order is told once a minute, as the risk guard tells its own
(``guard.gate.told_now``), and the next one says how many there were: a script that repeats it every
second would hold up the fills and the stops that go the same way.
"""

from __future__ import annotations

import re
import time
from typing import Any

from sudarshan.books import expected_mode
from sudarshan.books.exit_guard import position_of, trader_name
from sudarshan.books.sandbox_words import ORDER_NOT_CONFIRMED
from utils import real_threading
from utils.logging import get_logger

logger = get_logger(__name__)

#: On a failure event's answer: it may have gone, and its alert says so (services/alerts/router.py,
#: telegram_words._unplaced). An answer marked ``nothing_sent`` did not go.
MAY_HAVE_GONE = "may_have_gone"
#: On it too: what the alert says in place of the answer's own message.
SAY = "say"
#: What a sender is answered when there is no broker login, whether or not its key is right.
_NO_LOGIN = "Invalid openalgo apikey"
NOT_LOGGED_IN = "The app is not logged in to Upstox, so {what} was not sent. Log in to Upstox."
#: The two sentences an answer has when it knows itself that the order may have gone.
_SAYS_SO = ("may have been placed", "may have gone through")

TOLD_EVERY_S = 60.0
_TOLD_KEPT = 500
_lock = real_threading.Lock()
_tellings: dict[tuple[str, str, bool], tuple[float, int]] = {}
_now = time.monotonic
#: What an order is known by there: what it asks for, not its price or its quantity.
_ASKED = (
    "strategy", "underlying", "expiry_date", "offset", "option_type",
    "exchange", "symbol", "product", "action", "position_size",
)  # fmt: skip
_FIGURES = re.compile(r"\d[\d.,]*")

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


def _told_now(tell: str, words: str, unsure: bool) -> int | None:
    """None when this refusal of this order was told in the last minute (it is counted), else how
    many like it went untold since the last one that was (0 at first)."""
    key = (tell, _FIGURES.sub("#", words), unsure)
    now = _now()
    with _lock:
        if len(_tellings) > _TOLD_KEPT:
            for old in [k for k, (at, _n) in _tellings.items() if now - at >= TOLD_EVERY_S]:
                del _tellings[old]
        told = _tellings.get(key)
        if told is not None and now - told[0] < TOLD_EVERY_S:
            _tellings[key] = (told[0], told[1] + 1)
            return None
        _tellings[key] = (now, 0)
        return 0 if told is None else told[1]


def says_so(words: str) -> bool:
    """Whether an answer's words say themselves that the order may have gone."""
    return any(each in words for each in _SAYS_SO)


def broke(res: Any) -> bool:
    """Whether a broker's answer that is no success may have placed the order all the same: a 5xx,
    as ``surface_exits.refused`` reads it. A 4xx, or no answer object at all, sent nothing."""
    status = getattr(res, "status", None)
    return isinstance(status, int) and status >= 500


def login_ended() -> bool:
    """Whether today's login to Upstox is missing for certain. Yesterday's token stays stored until
    somebody opens the app, and Upstox answers a 401 to every order and every read. As
    ``broker_keys.live_broker``, but a record that could not be read says nothing: False."""
    from database.auth_db import Auth
    from utils.broker_keys import token_still_current

    try:
        rows = [row for row in Auth.query.filter_by(is_revoked=False).all() if row.auth]
        return not any(row.broker and token_still_current(row.name, row.broker) for row in rows)
    except Exception:
        logger.exception("Whether the login to Upstox is today's could not be read")
        return False


def _login_is_missing(res: Any = None) -> bool:
    """Whether nothing went because the login is missing. A refusal of Upstox's own (a 400) shows
    that there is one, whatever is on record."""
    return getattr(res, "status", None) in (None, 401, 403) and login_ended()


def _by_the_guard(res: Any) -> bool:
    """Whether the risk guard refused it: the guard tells its refusals itself, and one it did not
    mark is counted there for the next."""
    from sudarshan.guard.gate import RefusedResponse

    return isinstance(res, RefusedResponse)


def marked(
    answer: dict[str, Any], tell: str, res: Any = None, *, unsure: bool = False, heard: bool = False
) -> dict[str, Any]:
    """``answer`` as its failure event carries it: with the mark its alert is raised by and what the
    alert says, if it is to be told. ``res``: the broker's answer object. ``unsure``: the reply was
    lost or broke off, so it may have gone; then the alert says that, and not "Failed to place
    order". ``heard``: a guard refused it, which is told each time, whoever sent it (M5.13)."""
    if heard:
        return {**answer, "nothing_sent": True}
    if not tell or _by_the_guard(res):
        return answer
    unsure = unsure or broke(res)
    say = str(answer.get("message") or "")
    untold = _told_now(tell, say, unsure)
    if untold is None:
        return answer
    if unsure:
        marks = {"not_confirmed": True, MAY_HAVE_GONE: True}
        say = say if says_so(say) else ORDER_NOT_CONFIRMED
    else:
        marks = {"nothing_sent": True}
        if _NO_LOGIN in say or _login_is_missing(res):
            say = NOT_LOGGED_IN.format(what="the order")
    more = f" There were {untold} more like this since the last message." if untold > 1 else ""
    if untold == 1:
        more = " There was 1 more like this since the last message."
    return {**answer, **marks, SAY: f"{say}{more}"}


def exit_unsent(answer: dict[str, Any], order: dict[str, Any]) -> dict[str, Any]:
    """``answer`` of an Exit all, or of the close of one position, that did not go, as its event
    carries it. Its alert is raised in any case; without today's login it says that, and not "check
    your positions and try again"."""
    if answer.get("not_confirmed") or answer.get("positions"):
        return answer
    if _NO_LOGIN not in str(answer.get("message")) and not _login_is_missing():
        return answer
    what = "Exit all"
    if order.get("symbol"):
        product = order.get("product_type") or order.get("product")
        what = f"the exit of {trader_name(position_of(order.get('exchange'), order['symbol'], product))}"
    return {**answer, SAY: NOT_LOGGED_IN.format(what=what)}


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
        said = marked({"status": "error", "message": words}, tell)
        if "nothing_sent" not in said:
            return answer
        named = {
            "mode": "live",
            "api_type": api_type,
            "request_data": {key: value for key, value in order.items() if key != "apikey"},
            "api_key": api_key,
            "symbol": str(order.get("symbol") or ""),
            "exchange": str(order.get("exchange") or ""),
        }
        if api_type == "closeposition":
            said = exit_unsent(said, order)
            bus.publish(PositionClosedEvent(message=said[SAY], response_data=said, **named))
        else:
            bus.publish(OrderFailedEvent(error_message=said[SAY], response_data=said, **named))
    except Exception:
        logger.exception("An outside order that was never sent could not be told")
    return answer
