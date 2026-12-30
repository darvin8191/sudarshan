"""What Telegram says about an exit, an Exit all or a Cancel all, in the app's own words (M6.9).

Two places speak: the bot's /closeall reply (services/telegram_bot_service.py), which calls the
app through the openalgo SDK, and the order alert (services/telegram_alert_service.py), which
formats the app's own answer. A trader reads both on a phone and must never see a status code, an
SDK's wrapping or a JSON body; and a title must not say "Position Closed" or "All Orders
Cancelled" over a result that did not do it all.

An exit is a smart order to a position size of 0, and the request carries placeholders for the
side and quantity ("BUY", "0"): the order that went is sized from the book when it is sent. The
alert says the side and quantity sent (``sent`` in the answer, written where the order is sized:
broker/upstox/api/order_api.py and services/sandbox_service.py), or "to close the position" when
that is not known, never the placeholders; and "nothing sent", with the app's reason, when nothing
went. Only the app's own Exit (its strategy name) speaks in the app's Exit words.

Every answer that is not a success either says some of it may have gone (``not_confirmed``) or is
a refusal before anything was sent, and the titles say which ("not sent").
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any

from sudarshan.alerts.messages import contract_words
from sudarshan.autologin.schedule import IST
from sudarshan.books.exit_guard import NOTHING_OPEN
from sudarshan.books.outside_orders import MAY_HAVE_GONE, SAY, says_so
from sudarshan.books.sandbox_words import ORDER_NOT_CONFIRMED

EXIT_ALL_NOT_ALL_CLOSED = "Exit all did not close every position"
EXIT_ALL_NOT_CONFIRMED_TITLE = "Exit all not confirmed"
EXIT_ALL_NOT_SENT_TITLE = "Exit all not sent"
#: E61: an Exit all in Live whose orders have gone, and one with nothing open.
EXIT_ALL_SENT = "Exit all sent"
CLOSED_ONCE_FILLED = "Each position shows as closed once its exit has filled."
NO_OPEN_POSITIONS = "No open positions"
#: One position's close that is not the app's Exit (Flow's "Close Positions" node with a symbol).
POSITION_NOT_CLOSED = "Position not closed"
POSITION_CLOSE_NOT_CONFIRMED = "Position close not confirmed"
POSITION_CLOSE_SENT = "Position close sent"
CANCEL_ALL_NOT_ALL_CANCELLED = "Cancel all did not cancel every order"
#: v0.25.0 review 2, L5: the sandbox's and the Orders page's words, as a title ("No open orders
#: to cancel" before).
NO_WORKING_ORDERS = "No working orders to cancel"

#: The strategy name blueprints/orders.py gives the app's own Exit of one position, in both modes.
APP_EXIT_STRATEGY = "UI Exit Position"
EXIT_SENT = "Exit sent"
EXIT_NOT_SENT = "Exit not sent"
EXIT_NOT_CONFIRMED_TITLE = "Exit not confirmed"
NO_EXIT_SENT = "No exit sent"
SMART_ORDER_NOT_SENT = "Smart order not sent"
SMART_ORDER_NOT_CONFIRMED = "Smart order not confirmed"
TO_CLOSE = "to close the position"
NOTHING_WAS_OPEN = "no position was open, so nothing was sent."
EXIT_NOT_SENT_REASON = "Nothing was sent. Check Positions and try again."

#: E54: asked before /mode takes the app to Live, as the app's own switch asks (GoLiveQuestion.tsx).
GO_LIVE_QUESTION = (
    "*Switch to Live?*\n━━━━━━━━━━━━━━━\n\n"
    "From then on an order goes to your broker, with real money. So do orders from TradingView, a "
    "script or Flow.\n\nWhat you hold in the sandbox stays there."
)
GO_LIVE_ALREADY = "The app is in Live mode already."
MODE_KEPT = "Nothing was changed."

#: M5.13: an order the risk settings refused before anything was sent, by its API.
NOT_SENT_TITLES = {
    "placeorder": "Order not sent",
    "placesmartorder": SMART_ORDER_NOT_SENT,
    "basketorder": "Basket not sent",
    "splitorder": "Split order not sent",
    "optionsorder": "Options order not sent",
    "optionsmultiorder": "Multi-leg order not sent",
}
#: E59: the same orders when the sandbox broke on one: it may have been saved before it broke.
NOT_CONFIRMED_TITLES = {
    "placeorder": "Order not confirmed",
    "placesmartorder": SMART_ORDER_NOT_CONFIRMED,
    "basketorder": "Basket not confirmed",
    "splitorder": "Split order not confirmed",
    "optionsorder": "Options order not confirmed",
    "optionsmultiorder": "Multi-leg order not confirmed",
}
#: E59: one the sandbox took and rejected: Orders lists it so, with its number.
ORDER_REJECTED = "Order rejected"
#: The order module's sentence for an exit from flat, and what is true of a size already held.
NOTHING_FOUND_TO_EXIT = "No open position found"
ALREADY_THAT_SIZE = "The position is already at that size."
#: Upstox answered an order with success and no number (E59): it may have gone.
NO_ORDER_NUMBER = "Upstox gave no order number. Check Orders."

EXIT_ALL_NO_ANSWER = (
    "No answer came for Exit all: its exits may still be going through. Check Positions and "
    "Orders before sending again."
)
EXIT_ALL_UNREACHABLE = "The app could not be reached, so nothing was sent. Try again in a moment."
EXIT_ALL_NOT_CONFIRMED = (
    "Exit all is not confirmed: some exits may have gone through. Check Positions and Orders "
    "before sending it again."
)

# The SDK's own shape for every answer that is not a 200: "HTTP <code>: <body>".
_WRAPPED = re.compile(r"\AHTTP (\d{3}): (.*)\Z", re.S)
_MARKDOWN = re.compile(r"([_*`\[])")
#: Upstox's error code before its words ("UDAPI100050: "): nothing a trader can act on.
_ERROR_CODE = re.compile(r"\b[A-Z]{3,}\d{3,}\s*:\s*")


class Told(dict):
    """E59: the answer to an order whose refusal the owner's Telegram hears of by itself, because its
    failure event is marked ``nothing_sent`` (services/alerts/router.py). To every caller it is the
    same answer; the automation reads it, so that a strategy's refusal is told once and never by
    nobody."""


def markdown_safe(text: str) -> str:
    """``text`` for a Telegram Markdown message, its own underscores, stars and brackets kept."""
    return _MARKDOWN.sub(r"\\\1", text)


def without_lead(sentence: str, lead: str) -> str:
    """``sentence`` without a first sentence that only repeats ``lead``, the title above it."""
    if sentence.startswith(lead + "."):
        return sentence[len(lead) + 1 :].strip() or sentence
    return sentence


def sdk_sentence(answer: Any) -> tuple[str, str]:
    """What an SDK answer to Exit all says, as (title, sentence).

    The app's own sentence when it answered; when no answer came (a timeout), when nothing reached
    it (no connection), or when something else answered for it (a page that is not the app's
    JSON), one of ours, never the transport's words.
    """
    if not isinstance(answer, dict):
        return EXIT_ALL_NOT_CONFIRMED_TITLE, EXIT_ALL_NOT_CONFIRMED
    kind = answer.get("error_type")
    if kind == "timeout_error":
        return EXIT_ALL_NOT_CONFIRMED_TITLE, EXIT_ALL_NO_ANSWER
    if kind == "connection_error":
        return EXIT_ALL_NOT_SENT_TITLE, EXIT_ALL_UNREACHABLE
    message = answer.get("message")
    message = message.strip() if isinstance(message, str) else ""
    wrapped = _WRAPPED.match(message)
    if wrapped:
        try:
            body = json.loads(wrapped.group(2))
        except ValueError:
            body = None
        inner = body.get("message") if isinstance(body, dict) else None
        if isinstance(inner, str) and inner.strip():
            # Some exits went (the app says so), none did (a refusal: a 4xx), or it is not known.
            if body.get("not_confirmed"):
                return EXIT_ALL_NOT_ALL_CLOSED, inner.strip()
            if wrapped.group(1).startswith("4"):
                return EXIT_ALL_NOT_SENT_TITLE, inner.strip()
            return EXIT_ALL_NOT_CONFIRMED_TITLE, inner.strip()
        return EXIT_ALL_NOT_CONFIRMED_TITLE, EXIT_ALL_NOT_CONFIRMED
    if not message or kind in ("http_error", "json_error", "unknown_error"):
        return EXIT_ALL_NOT_CONFIRMED_TITLE, EXIT_ALL_NOT_CONFIRMED
    return EXIT_ALL_NOT_ALL_CLOSED, message


def exit_all_went(answer: dict[str, Any]) -> tuple[str, str]:
    """What an Exit all that answered success did, as (title, sentence). In Live its orders have only
    gone (E61: it said "Positions Closed" before any had filled); the sandbox fills them at once."""
    message = str(answer.get("message") or "").strip()
    if message.startswith(NOTHING_OPEN):
        return NO_OPEN_POSITIONS, message[len(NOTHING_OPEN) :].lstrip(". ") or "Nothing was sent."
    if answer.get("mode") == "analyze":
        return "Positions closed", message or "All positions closed"
    note = str(answer.get("note") or "").strip()
    return EXIT_ALL_SENT, f"{CLOSED_ONCE_FILLED} {note}".strip()


def exit_all_done_reply(answer: dict[str, Any]) -> str:
    """The bot's whole reply, in Markdown, for an Exit all that answered success."""
    title, sentence = exit_all_went(answer)
    return f"*{title}*\n━━━━━━━━━━━━━━━\n\n{markdown_safe(sentence)}"


def exit_all_done_line(answer: dict[str, Any]) -> str:
    """One Markdown line for a reply that says more than Exit all's result."""
    title, sentence = exit_all_went(answer)
    return markdown_safe(f"{title}. {sentence}")


def exit_all_failed_reply(answer: Any) -> str:
    """The bot's whole reply, in Markdown, for an Exit all that did not answer success."""
    title, sentence = sdk_sentence(answer)
    return f"*{title}*\n\n{markdown_safe(without_lead(sentence, title))}"


def exit_all_failed_line(answer: Any) -> str:
    """One Markdown line for a reply that says more than Exit all's result."""
    title, sentence = sdk_sentence(answer)
    return markdown_safe(f"{title}: {without_lead(sentence, title)}")


def _today() -> date:
    return datetime.now(IST).date()


def said_symbol(symbol: Any, mark: str = "`") -> str:
    """An instrument as an order alert names it. A future or an option is said in words, as the
    fill line that follows on Telegram says it ("NIFTY 27 OCT 25900 CE", the year when it is not
    this year's), never as its code (NIFTY27OCT2625900CE: v0.24.0 left open); a share keeps its
    symbol, set apart as before (``mark``). "Order Placed" first; every order alert since v0.29.2
    (E31). Only the message changes: what the order sent is the request's, untouched."""
    # A symbol an order was refused for was checked by nobody: a backtick in it would end the code.
    return contract_words(str(symbol or ""), _today()) or (
        f"{mark}{str(symbol).replace('`', '')}{mark}"
    )


def placed_symbol_line(order_data: dict[str, Any]) -> str:
    """The symbol line of an alert that names one instrument (``said_symbol``)."""
    return f"Symbol: {said_symbol(order_data.get('symbol', 'N/A'))}"


def _count(value: Any) -> int:
    return len(value) if isinstance(value, (list, tuple)) else 0


def alert_template(
    order_type: str, order_data: dict[str, Any], response: dict[str, Any], template: str
) -> str:
    """The order alert's title line over ``{details}``: its own words for what did not do it all."""
    succeeded = response.get("status") == "success"
    if is_app_exit(order_type, order_data):
        return f"*{app_exit_title(response)}*\n{{details}}"
    if order_type == "closeposition" and not succeeded:
        # Some exits may have gone (not_confirmed), or none did: every other answer that is
        # not a success is a refusal before anything was sent.
        went = bool(response.get("not_confirmed"))
        if order_data.get("symbol"):  # one position, closed by another surface (Flow's node)
            title = POSITION_CLOSE_NOT_CONFIRMED if went else POSITION_NOT_CLOSED
        else:  # an Exit all
            title = EXIT_ALL_NOT_ALL_CLOSED if went else EXIT_ALL_NOT_SENT_TITLE
        return f"*{title}*\n{{details}}"
    if order_type == "closeposition" and response.get("mode") != "analyze":  # E61: sent, not closed
        if order_data.get("symbol"):
            return f"*{POSITION_CLOSE_SENT}*\n{{details}}"
        return f"*{exit_all_went(response)[0]}*\n{{details}}"
    if order_type == "closeposition" and str(response.get("message")).startswith(NOTHING_OPEN):
        return f"*{NO_OPEN_POSITIONS}*\n{{details}}"
    if order_type == "placesmartorder" and not succeeded and _position_size(order_data) == 0:
        # Its lines say "nothing sent" with the reason, or what may have gone: never "Placed".
        went = bool(response.get("not_confirmed"))
        return f"*{SMART_ORDER_NOT_CONFIRMED if went else SMART_ORDER_NOT_SENT}*\n{{details}}"
    if order_type == "cancelallorder":
        # v0.25.0: an order the book shows working that it sent no cancel for (an after-market
        # order Upstox's own Cancel all leaves) is not cancelled either, and is not "none open".
        if (
            not succeeded
            or _count(response.get("failed_cancellations"))
            or _count(response.get("skipped_orders"))
        ):
            return f"*{CANCEL_ALL_NOT_ALL_CANCELLED}*\n{{details}}"
        if not _count(response.get("canceled_orders")):
            return f"*{NO_WORKING_ORDERS}*\n{{details}}"
    title = _unplaced(order_type, response)
    if title:  # M5.13, E59: refused, or not confirmed: never "Placed"
        return f"*{title}*\n{{details}}"
    if _numberless(order_type, response):
        return f"*{NOT_CONFIRMED_TITLES[order_type]}*\n{{details}}"
    if order_type == "placesmartorder" and _nothing_to_do(response):
        return f"*{SMART_ORDER_NOT_SENT}*\n{{details}}"
    return template


def _nothing_to_do(response: dict[str, Any]) -> bool:
    """Whether a smart order found the position where it should be (E59): a success with no order.
    An indicator that repeats its "long" was told as "Smart Order Placed, BUY 65" each time."""
    return response.get("status") == "success" and not response.get("orderid")


def _numberless(order_type: str, response: dict[str, Any]) -> bool:
    """E59: whether Upstox answered an order with success and gave it no number. It may have gone:
    the alert said "Placed" and "Order ID: None". An answer without the key sent no order."""
    return (
        order_type in ("placeorder", "placesmartorder")
        and response.get("status") == "success"
        and response.get("mode") != "analyze"
        and "orderid" in response
        and response["orderid"] in (None, "", "None")
    )


def _unplaced(order_type: str, response: dict[str, Any]) -> str | None:
    """The title of an order that was not placed, or may not have been; None for every other.

    Refused by the risk settings or a guard (``nothing_sent``, M5.13), or by the sandbox (E59),
    whose refusals come on the placed orders' own event: such an alert said "Order Placed", and a
    smart order's did not even say why. Live raises an alert for no other failure than an outside
    program's order (``outside_orders``, E62). An answer with each order's own result keeps its
    lines."""
    if order_type not in NOT_SENT_TITLES or response.get("status") == "success":
        return None
    if response.get("nothing_sent") is True:
        return NOT_SENT_TITLES[order_type]
    if response.get(MAY_HAVE_GONE) is True:  # E62: an outside program's, its reply lost in Live
        return NOT_CONFIRMED_TITLES[order_type]
    if response.get("mode") != "analyze" or response.get("results"):
        return None
    if response.get("not_confirmed") or response.get("message") == ORDER_NOT_CONFIRMED:
        return NOT_CONFIRMED_TITLES[order_type]
    return ORDER_REJECTED if response.get("orderid") else NOT_SENT_TITLES[order_type]


def not_sent_lines(
    order_type: str, order_data: dict[str, Any], response: dict[str, Any]
) -> list[str] | None:
    """M5.13: the alert's lines for an order that was refused (the risk guard, sudarshan/guard, and
    since E59 the sandbox) or that the sandbox did not confirm: what was asked, then why in the
    answer's own sentence, which names any exit the guard left unsent. None for an alert that keeps
    its own lines."""
    numberless = _numberless(order_type, response)
    if not (numberless or _unplaced(order_type, response)) or is_app_exit(order_type, order_data):
        return None
    closes = order_type == "placesmartorder" and _position_size(order_data) == 0
    if closes and not numberless:
        return None  # its own lines (smart_order_action_lines)
    lines = []
    if order_data.get("symbol"):
        lines.append(placed_symbol_line(order_data))
    elif order_data.get("underlying"):  # E62: an option asked for by its strike's place
        of = [order_data.get(each) for each in ("underlying", "offset", "option_type")]
        lines.append("Option of: " + markdown_safe(" ".join(str(each) for each in of if each)))
    if closes:
        lines.append(f"Asked: {TO_CLOSE}")
    elif order_data.get("action") and order_data.get("quantity"):
        lines.append(f"Asked: {order_data['action']} {order_data['quantity']}")
    if order_data.get("exchange"):
        lines.append("Exchange: " + markdown_safe(str(order_data["exchange"])))  # NSE_INDEX
    orders = order_data.get("orders") or order_data.get("legs")
    if isinstance(orders, list) and orders:
        lines.append(f"Orders in it: {len(orders)}")
    message = _reason(order_data, response)
    lines.append(markdown_safe(NO_ORDER_NUMBER if numberless else message or EXIT_NOT_SENT_REASON))
    return lines


def _reason(order_data: dict[str, Any], response: dict[str, Any]) -> str:
    """Why it did not go, for a trader: what the answer has for the alert (E62), else its message;
    either without Upstox's error code."""
    said = _ERROR_CODE.sub("", str(response.get(SAY) or response.get("message") or "")).strip()
    if _position_size(order_data) and said.startswith(NOTHING_FOUND_TO_EXIT):
        return ALREADY_THAT_SIZE  # a quantity of 0 toward a size that is held: no exit was asked
    return said


def split_failed_line(results: list[dict[str, Any]]) -> str:
    """What became of a split none of whose parts was placed (E62): one whose reply was lost may
    have gone all the same."""
    if any(says_so(str(each.get("message") or "")) for each in results):
        return "Not confirmed: some may have gone through. Check Orders before sending it again."
    return "All orders rejected"


def exit_all_done_lines(response: dict[str, Any]) -> list[str]:
    """The alert's lines for an Exit all that answered success: the sandbox's counts, or that its
    orders went (Live), or that nothing was open; and what it could not check."""
    title, sentence = exit_all_went(response)
    if title in (NO_OPEN_POSITIONS, EXIT_ALL_SENT):
        return [markdown_safe(sentence)]
    closed, failed = response.get("closed_positions", 0), response.get("failed_closures", 0)
    lines = [f"Closed: {closed} positions", f"Failed: {failed} positions"]
    note = [markdown_safe(str(response["note"]))] if response.get("note") else []
    return [*(lines if closed or failed else ["All positions closed successfully"]), *note]


def close_failed_line(order_data: dict[str, Any], response: dict[str, Any]) -> str:
    """The alert's line for an Exit all that did not succeed: its own sentence, no "Error:".

    One position's exit has its own lines (``app_exit_lines``).
    """
    message = str(response.get(SAY) or response.get("message") or "").strip()
    return markdown_safe(without_lead(message, EXIT_ALL_NOT_ALL_CLOSED) or EXIT_ALL_NOT_CONFIRMED)


def cancel_all_failed_line(response: dict[str, Any]) -> str:
    """The alert's line for a Cancel all that did not go through: the app's own reason."""
    message = str(response.get("message") or "").strip()
    reason = without_lead(message, CANCEL_ALL_NOT_ALL_CANCELLED) if message else ""
    return markdown_safe(reason or "Nothing was cancelled. Check Orders and try again.")


def cancel_all_left_lines(response: dict[str, Any]) -> list[str]:
    """v0.25.0: the working orders a Cancel all sent no cancel for, and the reasons given for the
    cancels Upstox refused (Live, with SUDARSHAN_CANCEL_ALL_EVERY_OPEN on), when there are any."""
    lines = []
    left = _count(response.get("skipped_orders"))
    note = " ".join(str(response.get("note") or "").split())
    if left and note:  # v0.26.0: Cancel all ran out of its time; the sentence names them
        lines.append(markdown_safe(note))
    elif left == 1:
        lines.append("Not included: 1 working order (cancel it on its own in Orders)")
    elif left:
        lines.append(f"Not included: {left} working orders (cancel them one by one in Orders)")
    reasons: list[str] = []
    for refusal in response.get("refusals") or []:
        said = (
            " ".join(str(refusal.get("message") or "").split()) if isinstance(refusal, dict) else ""
        )
        if said and said not in reasons:
            reasons.append(said)
    if reasons:
        lines.append(
            markdown_safe(f"{'Reason' if len(reasons) == 1 else 'Reasons'}: " + " ".join(reasons))
        )
    return lines


def cancel_all_unsure_line(response: dict[str, Any]) -> str | None:
    """A line for the cancels that got no usable answer, when there were any."""
    unsure = _count(response.get("not_confirmed_cancellations"))
    if not unsure:
        return None
    return (
        f"Not confirmed: {unsure} {'order' if unsure == 1 else 'orders'} (may have been "
        "cancelled; check their status before cancelling again)"
    )


def is_app_exit(order_type: str, order_data: dict[str, Any]) -> bool:
    """Whether an alert is for the app's own Exit of one position (live or Analyze mode).

    Live, the close route publishes it as a ``closeposition``; in Analyze mode it is the
    sandbox's smart order. Both carry the strategy name the route gives it, and only that
    name: a ``closeposition`` from anything else is an Exit all, or Flow's close node.
    """
    if order_data.get("strategy") != APP_EXIT_STRATEGY:
        return False
    return order_type in ("closeposition", "placesmartorder")


def _sent(response: dict[str, Any]) -> dict[str, Any] | None:
    """The side and quantity the order that went was sized to, when the answer says."""
    sent = response.get("sent")
    if not isinstance(sent, dict):
        return None
    action = str(sent.get("action") or "").strip().upper()
    try:
        quantity = int(sent.get("quantity"))
    except (TypeError, ValueError):
        return None
    if action not in ("BUY", "SELL") or quantity <= 0:
        return None
    return {"action": action, "quantity": quantity, "closes": bool(sent.get("closes"))}


def _order_ids_line(response: dict[str, Any]) -> str:
    """The order it placed, or every slice of it when the broker sliced it."""
    ids = [str(each) for each in response.get("orderids") or [] if str(each).strip()]
    if len(ids) > 1:
        return "Order IDs: " + ", ".join(f"`{each}`" for each in ids[:5])
    return f"Order ID: `{response.get('orderid', 'N/A')}`"


def app_exit_title(response: dict[str, Any]) -> str:
    """What became of the app's own Exit, as the alert's title."""
    if response.get("status") != "success":
        return EXIT_NOT_CONFIRMED_TITLE if response.get("not_confirmed") else EXIT_NOT_SENT
    return EXIT_SENT if response.get("orderid") else NO_EXIT_SENT


def app_exit_lines(order_data: dict[str, Any], response: dict[str, Any]) -> list[str]:
    """The alert's lines for the app's own Exit: the position, what was sent, and its order or
    the app's own reason (the words the phone showed)."""
    symbol = str(order_data.get("symbol") or "").strip()
    # E31 (v0.29.2): a contract in words, as the fill line after it says it.
    symbol = contract_words(symbol, _today()) or markdown_safe(symbol)
    # Live it is "product"; the sandbox's smart order calls it "product_type".
    product = order_data.get("product") or order_data.get("product_type")
    where = [str(part or "").strip() for part in (order_data.get("exchange"), product)]
    where = [part for part in where if part]
    position = f"{symbol} ({', '.join(where)})" if where else symbol
    succeeded = response.get("status") == "success"
    if succeeded and not response.get("orderid"):
        return [f"{position}: {NOTHING_WAS_OPEN}"]
    sent = _sent(response)
    if not succeeded and not response.get("not_confirmed"):
        reason = str(response.get("message") or "").strip()
        return [position, markdown_safe(reason or EXIT_NOT_SENT_REASON)]
    how = f"{sent['action'].lower()} {sent['quantity']} to close" if sent else TO_CLOSE
    if succeeded:
        return [f"{position}, {how}", _order_ids_line(response)]
    reason = str(response.get("message") or "").strip()
    return [f"{position}, {how}", markdown_safe(reason or EXIT_NOT_SENT_REASON)]


def _position_size(order_data: dict[str, Any]) -> int | None:
    """A smart order's target position size, or None when it does not say one."""
    try:
        return int(str(order_data.get("position_size", "")).strip())
    except ValueError:
        return None


def smart_order_action_lines(order_data: dict[str, Any], response: dict[str, Any]) -> list[str]:
    """A smart order alert's lines for what it does, between its symbol and its exchange.

    A position size of 0 says the side and quantity sent ("SELL 65 to close"), or "to close the
    position" when that is not known, never the request's placeholders; nothing sent says so, with
    the app's reason. Every other smart order keeps upstream's three lines, but one that found
    nothing to do says that nothing was sent.
    """
    target = _position_size(order_data)
    if target != 0 and not _nothing_to_do(response):
        return [
            f"Action: {order_data.get('action', 'N/A')}",
            f"Quantity: {order_data.get('quantity', 'N/A')}",
            f"Position Size: {order_data.get('position_size', 'N/A')}",
        ]
    succeeded = response.get("status") == "success"
    reason = _reason(order_data, response)
    because = [markdown_safe(reason)] if reason else []
    if (succeeded and not response.get("orderid")) or (
        not succeeded and not response.get("not_confirmed")
    ):
        # Nothing was sent: no position to close, a refusal, or its exit already on its way.
        return ["Action: nothing sent", *because]
    sent = _sent(response)
    if sent is None:
        return [f"Action: {TO_CLOSE}", *([] if succeeded else because)]
    to_close = " to close" if sent["closes"] else ""
    return [
        f"Action: {sent['action']} {sent['quantity']}{to_close}",
        *([] if succeeded else because),
    ]
