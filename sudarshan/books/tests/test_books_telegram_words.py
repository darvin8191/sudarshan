"""What Telegram says about Exit all and Cancel all (M6.9, sudarshan/books/telegram_words.py).

The bot's /closeall reply comes through the openalgo SDK, which wraps every answer that is not a
200 as "HTTP <code>: <body>"; the trader reads the app's own sentence, never that. The order alert
gives a failed or partial Exit all, and a Cancel all that did not cancel everything, titles of
their own; "Position Closed" and "All Orders Cancelled" stay for what did.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from sudarshan.books import telegram_words as words
from sudarshan.books.exit_guard import EXIT_ALL_BEING_PLACED

NOT_READ = (
    "Nothing was sent: the positions could not be read from Upstox. Check Positions and try again."
)
REFUSED = {"status": "error", "message": NOT_READ}
NOT_CANCELLED = "Nothing was cancelled: the orders could not be read from the broker. Check Orders and try again."
SEMI_AUTO = (
    "Cancel all orders operation is not allowed in Semi-Auto mode. Please switch to Auto mode to "
    "cancel orders."
)
PARTIAL = (
    "Exit all did not close every position. Of 3 exits, 2 were sent and 1 was refused "
    "(UDAPI1026_X: margin). Check Positions and Orders before sending again."
)


def _sdk_answer(handler):
    """What the real openalgo SDK hands the bot for /closeall, the server answering ``handler``."""
    from openalgo import api as openalgo_api

    client = openalgo_api(api_key="test-only-key", host="http://sdk.test")
    client.client = httpx.Client(transport=httpx.MockTransport(handler))
    return client.closeposition()


def _json(code, body):
    return lambda request: httpx.Response(code, json=body)


def _raise(error):
    def handler(request):
        raise error("no answer", request=request)

    return handler


SKIPPED_ALL = (
    "Exit all did not close every position. Of 1 exit, 1 was not sent. An exit for NIFTY 25900 CE "
    "is already on its way (sent 10:52:13). Check Orders, and exit it again only if it is still "
    "open."
)
SKIPPED_SOME = SKIPPED_ALL.replace(
    "Of 1 exit, 1 was not sent", "Of 2 exits, 1 was sent and 1 was not sent"
)


@pytest.mark.parametrize(
    ("handler", "title", "sentence"),
    [
        (
            _json(424, {"status": "error", "message": NOT_READ}),
            words.EXIT_ALL_NOT_SENT_TITLE,
            NOT_READ,
        ),
        (
            _json(409, {"status": "error", "message": EXIT_ALL_BEING_PLACED}),
            words.EXIT_ALL_NOT_SENT_TITLE,
            EXIT_ALL_BEING_PLACED,
        ),
        (
            _json(409, {"status": "error", "message": SKIPPED_ALL}),
            words.EXIT_ALL_NOT_SENT_TITLE,
            SKIPPED_ALL,
        ),
        (
            _json(409, {"status": "error", "message": SKIPPED_SOME, "not_confirmed": True}),
            words.EXIT_ALL_NOT_ALL_CLOSED,
            SKIPPED_SOME,
        ),
        (
            _json(502, {"status": "error", "message": PARTIAL, "not_confirmed": True}),
            words.EXIT_ALL_NOT_ALL_CLOSED,
            PARTIAL,
        ),
        (
            _json(500, {"status": "error", "message": "Failed to close all positions"}),
            words.EXIT_ALL_NOT_CONFIRMED_TITLE,
            "Failed to close all positions",
        ),
        (
            _json(200, {"status": "error", "message": "Upstox refused: market closed."}),
            words.EXIT_ALL_NOT_ALL_CLOSED,
            "Upstox refused: market closed.",
        ),
        (
            lambda request: httpx.Response(502, text="<html><h1>502 Bad Gateway</h1></html>"),
            words.EXIT_ALL_NOT_CONFIRMED_TITLE,
            words.EXIT_ALL_NOT_CONFIRMED,
        ),
        (_raise(httpx.ReadTimeout), words.EXIT_ALL_NOT_CONFIRMED_TITLE, words.EXIT_ALL_NO_ANSWER),
        (_raise(httpx.ConnectError), words.EXIT_ALL_NOT_SENT_TITLE, words.EXIT_ALL_UNREACHABLE),
    ],
    ids=[
        "424",
        "409",
        "409 every position busy",
        "409 some sent",
        "502 partial",
        "500 that does not say",
        "200 error",
        "gateway page",
        "timeout",
        "unreachable",
    ],
)
def test_the_sdk_s_answer_reads_as_the_app_s_own_sentence(handler, title, sentence):
    answer = _sdk_answer(handler)
    assert words.sdk_sentence(answer) == (title, sentence)
    reply = words.exit_all_failed_reply(answer)
    assert reply.startswith(f"*{title}*\n\n")
    for leak in ("HTTP", "{", "status", "error_type", "<html"):
        assert leak not in reply


def test_a_title_is_not_said_twice_and_markdown_stays_whole():
    answer = _sdk_answer(_json(502, {"status": "error", "message": PARTIAL, "not_confirmed": True}))
    assert words.exit_all_failed_reply(answer) == (
        "*Exit all did not close every position*\n\n"
        "Of 3 exits, 2 were sent and 1 was refused (UDAPI1026\\_X: margin). "
        "Check Positions and Orders before sending again."
    )
    assert words.exit_all_failed_line(answer) == (
        "Exit all did not close every position: Of 3 exits, 2 were sent and 1 was refused "
        "(UDAPI1026\\_X: margin). Check Positions and Orders before sending again."
    )


@pytest.mark.parametrize(
    ("callback", "answer", "said"),
    [
        ("confirm_closeall", _json(424, REFUSED), f"*Exit all not sent*\n\n{NOT_READ}"),
        (
            "confirm_closeall_with_strategies",
            _json(424, REFUSED),
            f"Exit all not sent: {NOT_READ}",
        ),
        # E61: "Positions Closed" stood over orders that had only gone.
        (
            "confirm_closeall",
            _json(200, {"status": "success", "message": "All Open Positions Squared Off"}),
            f"*Exit all sent*\n━━━━━━━━━━━━━━━\n\n{words.CLOSED_ONCE_FILLED}",
        ),
        (
            "confirm_closeall_with_strategies",
            _json(200, {"status": "success", "message": "All Open Positions Squared Off"}),
            f"Exit all sent. {words.CLOSED_ONCE_FILLED}",
        ),
        (
            "confirm_closeall",
            _json(200, {"status": "success", "message": "No open positions to close"}),
            "*No open positions*\n━━━━━━━━━━━━━━━\n\nNothing was sent.",
        ),
        (
            "confirm_closeall",
            _json(200, {"status": "success", "message": "Closed 2 positions", "mode": "analyze"}),
            "*Positions closed*\n━━━━━━━━━━━━━━━\n\nClosed 2 positions",
        ),
    ],
    ids=[
        "/closeall",
        "/closeall and stop strategies",
        "sent",
        "sent, and stop strategies",
        "nothing open",
        "closed in the sandbox",
    ],
)
def test_the_bot_s_closeall_reply_says_the_app_s_sentence(monkeypatch, callback, answer, said):
    import services.telegram_bot_service as bot

    service = bot.TelegramBotService()
    client = MagicMock()
    client.closeposition.return_value = _sdk_answer(answer)
    monkeypatch.setattr(bot, "get_telegram_user", lambda telegram_id: {"telegram_id": telegram_id})
    monkeypatch.setattr(bot, "log_command", lambda *args, **kwargs: None)
    monkeypatch.setattr(bot, "_running_python_strategies", lambda: [])
    monkeypatch.setattr(service, "_get_sdk_client", lambda telegram_id: client)
    # "Close all + Stop strategies" acts on this server, so since v0.5.2 (upstream 81fe8eb4) the
    # bot checks at the press that the chat is linked with this server's API key: the owner's is.
    monkeypatch.setattr(bot, "get_user_credentials", lambda telegram_id: {"api_key": "owner-key"})
    monkeypatch.setattr(
        bot, "get_username_by_apikey", lambda key: "owner" if key == "owner-key" else None
    )
    query = MagicMock(data=callback, answer=AsyncMock(), edit_message_text=AsyncMock())
    query.from_user.id = 7
    query.message.chat.id = 9
    context = MagicMock()
    context.bot.send_message = AsyncMock()

    asyncio.run(service.button_callback(MagicMock(callback_query=query), context))

    sent = context.bot.send_message.call_args.kwargs
    assert said in sent["text"]
    assert "HTTP" not in sent["text"] and "{" not in sent["text"]
    assert sent["parse_mode"] == "Markdown"


# -- The order alert's titles ------------------------------------------------------------------


@pytest.fixture
def alerts(monkeypatch):
    """The real alert service, its user lookups stubbed; collects each message it would send."""
    import services.telegram_alert_service as alert_module

    service = alert_module.TelegramAlertService()
    monkeypatch.setattr(service, "is_bot_active", lambda: True)
    monkeypatch.setattr(alert_module, "get_username_by_apikey", lambda key: "owner")
    monkeypatch.setattr(
        alert_module,
        "get_telegram_user_by_username",
        lambda user: {"telegram_id": 1, "notifications_enabled": True},
    )
    sent: list[str] = []
    monkeypatch.setattr(
        alert_module.alert_executor, "submit", lambda fn, telegram_id, message: sent.append(message)
    )

    def send(order_type, response, order_data=None):
        service.send_order_alert(
            order_type, {"strategy": "Exit all", **(order_data or {})}, response, "key"
        )
        [message] = sent[-1:]
        return message

    return send


def test_an_exit_all_that_skipped_many_positions_fits_one_telegram_message(alerts):
    """Forty positions each held back by a stop, forty more late: the alert stays a message."""
    import broker.upstox.api.order_api as upstox
    from sudarshan.books.exit_guard import WorkingOrder, order_working

    stop = WorkingOrder("SELL", 65, "SL-M", 0.0, 98.5, "251027000123456", "10:42:20")
    skipped = [
        order_working(("NFO", f"NIFTY27OCT26{25000 + 50 * n}CE", "MIS"), [stop], 130)
        for n in range(40)
    ]
    late = [("NFO", f"BANKNIFTY27OCT26{57000 + 100 * n}PE", "NRML") for n in range(40)]
    body, _ = upstox._close_all_summary(
        {"sent": 0, "refused": 0, "unknown": 0}, 0, 0, "", skipped, late, False
    )
    message = alerts("closeposition", body)
    assert len(message) < 4096, len(message)
    assert "30 more positions were not sent either. Check Positions." in message


def test_the_note_on_an_exit_all_that_closed_everything_keeps_its_own_markdown(alerts):
    """The second review's T6: the note line is escaped like every other line it did not write."""
    message = alerts(
        "closeposition",
        {"status": "success", "message": "All Open Positions Squared Off", "note": "a_b *c* [d]"},
    )
    assert f"{words.CLOSED_ONCE_FILLED} a\\_b \\*c\\* \\[d]\nTime: " in message


@pytest.mark.parametrize(
    ("response", "title", "line"),
    [
        (
            {"status": "error", "message": PARTIAL, "not_confirmed": True},
            "*Exit all did not close every position*",
            "Of 3 exits, 2 were sent and 1 was refused (UDAPI1026\\_X: margin). Check Positions",
        ),
        (
            {"status": "error", "message": EXIT_ALL_BEING_PLACED},
            "*Exit all not sent*",
            EXIT_ALL_BEING_PLACED,
        ),
        (
            {"status": "error", "message": SKIPPED_ALL},
            "*Exit all not sent*",
            "Of 1 exit, 1 was not sent. An exit for NIFTY 25900 CE is already on its way",
        ),
        (
            {"status": "error", "message": SKIPPED_SOME, "not_confirmed": True},
            "*Exit all did not close every position*",
            "Of 2 exits, 1 was sent and 1 was not sent. An exit for NIFTY 25900 CE",
        ),
        (
            # E61: in Live its orders have gone, and none of them has filled yet.
            {"status": "success", "message": "All Open Positions Squared Off"},
            "*Exit all sent*",
            "Each position shows as closed once its exit has filled.",
        ),
        (
            {"status": "success", "message": "No open positions to close"},
            "*No open positions*",
            "Nothing was sent.",
        ),
        (
            {
                "status": "success",
                "message": "Closed 2 positions",
                "mode": "analyze",
                "closed_positions": 2,
                "failed_closures": 0,
            },
            "*Position Closed*",
            "Closed: 2 positions\nFailed: 0 positions",
        ),
        (
            {"status": "success", "message": "No open positions to close", "mode": "analyze"},
            "*No open positions*",
            "Nothing was sent.",
        ),
        (
            {
                "status": "success",
                "message": "All Open Positions Squared Off. The open orders could not be read.",
                "note": "The open orders could not be read from Upstox, so an order already "
                "working to close a position was not looked for. Check Orders.",
            },
            "*Exit all sent*",
            "once its exit has filled. The open orders could not be read from Upstox, "
            "so an order already working to close a position was not looked for. Check Orders.",
        ),
    ],
    ids=[
        "partial",
        "refused while one is placed",
        "every position busy",
        "some sent, one busy",
        "every exit sent",
        "nothing open",
        "the sandbox closed two",
        "nothing open in the sandbox",
        "every exit sent, the orders not read",
    ],
)
def test_an_exit_all_alert_has_its_own_title(alerts, response, title, line):
    message = alerts("closeposition", response)
    assert message.startswith(title + "\n")
    assert line in message
    assert "Error:" not in message


FLOW_CLOSE = {"strategy": "flow_workflow", "symbol": "SBIN", "exchange": "NSE", "product": "MIS"}


@pytest.mark.parametrize(
    ("response", "title", "lines"),
    [
        (
            {"status": "success", "message": "Position close order placed.", "orderid": "1"},
            "*Position close sent*",
            "Symbol: `SBIN`\nExchange: NSE\nProduct: MIS\nOrder ID: `1`",
        ),
        (
            {
                "status": "error",
                "message": "An exit for SBIN is already on its way (sent 10:52:13).",
            },
            "*Position not closed*",
            "An exit for SBIN is already on its way (sent 10:52:13).",
        ),
        (
            {
                "status": "error",
                "message": "This exit is not confirmed: it may have gone through.",
                "not_confirmed": True,
            },
            "*Position close not confirmed*",
            "This exit is not confirmed: it may have gone through.",
        ),
    ],
    ids=["closed", "refused: on its way", "not confirmed"],
)
def test_flow_s_close_node_naming_a_position_does_not_speak_as_the_app_s_exit(
    alerts, response, title, lines
):
    """A live Flow "Close Positions" node with a symbol used to read as the app's own Exit, and
    said "No exit sent" over a close that had closed every position (the review's M5)."""
    message = alerts("closeposition", response, order_data=FLOW_CLOSE)
    assert message.startswith(title + "\n")
    assert lines in message
    assert "Exit sent" not in message and "No exit sent" not in message


def test_a_cancel_all_reason_keeps_its_markdown_characters_whole(alerts):
    message = alerts("cancelallorder", {"status": "error", "message": "order_id [A1] *gone*"})
    assert "order\\_id \\[A1] \\*gone\\*" in message


@pytest.mark.parametrize(
    ("response", "title", "line"),
    [
        (
            {"status": "success", "canceled_orders": [], "failed_cancellations": []},
            "*No working orders to cancel*",
            "Cancelled: 0 orders",
        ),
        (
            {
                "status": "success",
                "canceled_orders": ["A1"],
                "failed_cancellations": ["A2", "A3"],
                "not_confirmed_cancellations": ["A3"],
            },
            "*Cancel all did not cancel every order*",
            "Not confirmed: 1 order (may have been cancelled; check their status before "
            "cancelling again)",
        ),
        (
            {"status": "success", "canceled_orders": [], "failed_cancellations": ["A2"]},
            "*Cancel all did not cancel every order*",
            "Failed: 1 orders",
        ),
        (
            {"status": "success", "canceled_orders": ["A1", "A2"], "failed_cancellations": []},
            "*All Orders Cancelled*",
            "Cancelled: 2 orders",
        ),
        (
            {"status": "error", "message": NOT_CANCELLED},
            "*Cancel all did not cancel every order*",
            NOT_CANCELLED,
        ),
        (
            {"status": "error", "message": SEMI_AUTO},
            "*Cancel all did not cancel every order*",
            SEMI_AUTO,
        ),
    ],
    ids=[
        "none open",
        "some not confirmed",
        "none cancelled",
        "all cancelled",
        "orders not read",
        "refused in semi-auto",
    ],
)
def test_a_cancel_all_alert_says_what_it_did(alerts, response, title, line):
    message = alerts("cancelallorder", response)
    assert message.startswith(title + "\n")
    assert line in message


@pytest.mark.parametrize(
    ("response", "lines"),
    [
        (
            {
                "status": "success",
                "canceled_orders": [],
                "failed_cancellations": [],
                "skipped_orders": ["A1"],
            },
            [
                "Cancelled: 0 orders",
                "Not included: 1 working order (cancel it on its own in Orders)",
            ],
        ),
        (
            {
                "status": "success",
                "canceled_orders": ["A1", "A2"],
                "failed_cancellations": [],
                "skipped_orders": ["A3", "A4"],
            },
            [
                "Cancelled: 2 orders",
                "Not included: 2 working orders (cancel them one by one in Orders)",
            ],
        ),
        (
            {
                "status": "success",
                "canceled_orders": ["A1"],
                "failed_cancellations": ["A2", "A3"],
                "refusals": [
                    {"orderid": "A2", "message": "Order is being modified. Try again later."},
                    {"orderid": "A3", "message": "Order is being modified. Try again later."},
                ],
            },
            ["Failed: 2 orders", "Reason: Order is being modified. Try again later."],
        ),
    ],
    ids=["only orders left working", "some cancelled, some left", "refused with a reason"],
)
def test_a_cancel_all_that_left_orders_working_says_so(alerts, response, lines):
    """v0.25.0: Upstox's own Cancel all sends no cancel for an after-market order (nor ten more
    of the statuses the order book shows as open). Its answer now names them, and the alert said
    "No open orders to cancel" or "All Orders Cancelled" with them still working."""
    message = alerts("cancelallorder", response)
    assert message.startswith("*Cancel all did not cancel every order*\n")
    for line in lines:
        assert line in message


@pytest.mark.parametrize(
    ("rows", "summary"),
    [
        (
            [("NIFTY27OCT2625900CE", "NFO", "MIS", 65), ("GOLDBEES", "NSE", "CNC", -40)],
            "Active Positions: 1\n├ Long Positions: 1\n├ Short Positions: 0\n"
            "└ Sold from holdings: 1",
        ),
        (
            [("NIFTY27OCT2625900CE", "NFO", "NRML", -65)],
            "Active Positions: 1\n├ Long Positions: 0\n└ Short Positions: 1",
        ),
    ],
    ids=["shares sold out of the holdings", "a sold option"],
)
def test_positions_never_calls_sold_shares_a_short(monkeypatch, rows, summary):
    """E61: the bot's /positions listed 40 shares sold for delivery as a short position."""
    import services.telegram_bot_service as bot

    service = bot.TelegramBotService()
    client = MagicMock()
    client.positionbook.return_value = {
        "status": "success",
        "data": [
            {"symbol": s, "exchange": e, "product": p, "quantity": q, "average_price": "10"}
            for s, e, p, q in rows
        ],
    }
    monkeypatch.setattr(bot, "get_telegram_user", lambda telegram_id: {"telegram_id": telegram_id})
    monkeypatch.setattr(bot, "log_command", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "_get_sdk_client", lambda telegram_id: client)
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    asyncio.run(service.cmd_positions(update, MagicMock()))
    said = update.message.reply_text.call_args.args[0]
    assert said.endswith(summary)
    assert ("[SOLD]" in said, "[SHORT]" in said) == ("Sold" in summary, "Sold" not in summary)


def test_the_bot_s_menu_never_calls_sold_shares_a_short():
    import services.telegram_bot_service as bot

    rows = [
        {"symbol": "GOLDBEES", "exchange": "NSE", "product": "CNC", "quantity": -40},
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "quantity": -10},
    ]
    said = bot.TelegramBotService()._format_positions({"status": "success", "data": rows})
    assert "[SOLD] *GOLDBEES* (NSE)\n├ SOLD, from your holdings\n└ Qty: 40" in said
    assert "[SHORT] *SBIN* (NSE)\n├ SHORT\n└ Qty: 10" in said


@pytest.mark.parametrize(
    ("order_type", "position_size", "title", "asked"),
    [
        ("placeorder", None, "Order not confirmed", "Asked: BUY 65"),
        ("placesmartorder", 65, "Smart order not confirmed", "Asked: BUY 65"),
        ("placesmartorder", 0, "Smart order not confirmed", "Asked: to close the position"),
    ],
)
def test_an_order_upstox_gave_no_number_is_not_said_to_be_placed(
    alerts, order_type, position_size, title, asked
):
    """E59: it said "Smart Order Placed" and "Order ID: None", and of an exit "nothing sent"."""
    order = {
        "symbol": "SBIN",
        "exchange": "NSE",
        "action": "BUY",
        "quantity": 65,
        "strategy": "ORB",
    }
    if position_size is not None:
        order["position_size"] = position_size
    text = alerts(order_type, {"status": "success", "orderid": None}, order_data=order)
    assert text.startswith(f"*{title}*") and asked in text
    assert "Upstox gave no order number. Check Orders." in text
    assert "Placed" not in text and "None" not in text and "nothing sent" not in text
