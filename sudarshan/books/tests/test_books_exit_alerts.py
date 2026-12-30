"""What Telegram says about an exit (M6.9, sudarshan/books/telegram_words.py).

The app's own Exit of one position is a smart order to a position size of 0, and its request
carries placeholders ("BUY", quantity 0). The owner's Analyze-mode Exit of RELIANCE (long 1, CNC)
arrived as "Smart Order Placed ... Action: BUY / Quantity: 0 / Position Size: 0", which reads as a
buy of nothing; it was a sell of 1 to close. The alert now says what was sent, in the app's words,
in both modes, and a smart order to a position size of 0 from any surface never shows the
placeholders: the side and quantity sent when known (they are written where the order is sized),
else "to close the position".
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import pytest

import blueprints.orders as orders
import utils.session as session_utils

AT = datetime(2026, 10, 27, 10, 52, 13)
LIVE = "*LIVE MODE - Real Order*\n─────────────────────\n"
ANALYZE = "*ANALYZE MODE - No Real Order*\n─────────────────────\n"

# What blueprints/orders.py's Exit sends for RELIANCE, live (its log copy) and in Analyze mode.
LIVE_EXIT = {
    "strategy": "UI Exit Position",
    "exchange": "NSE",
    "symbol": "RELIANCE",
    "action": "BUY",
    "product": "CNC",
    "pricetype": "MARKET",
    "quantity": "0",
    "price": "0",
    "trigger_price": "0",
    "disclosed_quantity": "0",
    "position_size": "0",
    "api_type": "closeposition",
}
ANALYZE_EXIT = {
    **{key: value for key, value in LIVE_EXIT.items() if key != "product"},
    "product_type": "CNC",
    "api_type": "placesmartorder",
}
SOLD_1 = {"action": "SELL", "quantity": 1, "closes": True}
NOT_CONFIRMED = (
    "This exit is not confirmed: it may have gone through. Check Orders before sending it again."
)
BUSY = "Another order for RELIANCE is still being processed. Try again in a moment."


@pytest.fixture
def alert(monkeypatch):
    """The real alert service at 10:52:13, its user lookups stubbed: the message it would send."""
    import services.telegram_alert_service as alert_module

    class Clock:
        @staticmethod
        def now():
            return AT

    service = alert_module.TelegramAlertService()
    monkeypatch.setattr(alert_module, "datetime", Clock)
    # The words leave the year out when the expiry is this year's: 2026 here, whatever the clock.
    monkeypatch.setattr("sudarshan.books.telegram_words._today", AT.date)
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

    def send(order_type, order_data, response):
        service.send_order_alert(order_type, dict(order_data), dict(response), "key")
        [message] = sent[-1:]
        return message

    return send


# -- The app's own Exit, in both modes ----------------------------------------------------------


@pytest.mark.parametrize(
    ("order_type", "order_data", "response", "text"),
    [
        (
            "closeposition",
            LIVE_EXIT,
            {
                "status": "success",
                "message": "Position close order placed successfully.",
                "orderid": "251027000000123",
                "sent": SOLD_1,
            },
            "*Exit sent*\n" + LIVE + "RELIANCE (NSE, CNC), sell 1 to close\n"
            "Order ID: `251027000000123`\nTime: 10:52:13",
        ),
        (
            "placesmartorder",
            ANALYZE_EXIT,
            {"status": "success", "orderid": "26102710521301", "mode": "analyze", "sent": SOLD_1},
            "*Exit sent*\n" + ANALYZE + "RELIANCE (NSE, CNC), sell 1 to close\n"
            "Order ID: `26102710521301`\nTime: 10:52:13",
        ),
        (
            "closeposition",
            {
                **LIVE_EXIT,
                "symbol": "BANKNIFTY27OCT2657500PE",
                "exchange": "NFO",
                "product": "NRML",
            },
            {
                "status": "success",
                "orderid": "251027000000124",
                "sent": {"action": "BUY", "quantity": 30, "closes": True},
            },
            "*Exit sent*\n" + LIVE + "BANKNIFTY 27 OCT 57500 PE (NFO, NRML), buy 30 to close\n"
            "Order ID: `251027000000124`\nTime: 10:52:13",
        ),
        (
            "closeposition",
            LIVE_EXIT,
            {"status": "success", "orderid": "251027000000125"},
            "*Exit sent*\n" + LIVE + "RELIANCE (NSE, CNC), to close the position\n"
            "Order ID: `251027000000125`\nTime: 10:52:13",
        ),
        (
            "closeposition",
            LIVE_EXIT,
            {
                "status": "success",
                "orderid": "251027000000126",
                "orderids": ["251027000000126", "251027000000127"],
                "sent": {"action": "SELL", "quantity": 1950, "closes": True},
            },
            "*Exit sent*\n" + LIVE + "RELIANCE (NSE, CNC), sell 1950 to close\n"
            "Order IDs: `251027000000126`, `251027000000127`\nTime: 10:52:13",
        ),
        (
            "closeposition",
            LIVE_EXIT,
            {"status": "error", "message": NOT_CONFIRMED, "not_confirmed": True},
            "*Exit not confirmed*\n"
            + LIVE
            + "RELIANCE (NSE, CNC), to close the position\n"
            + NOT_CONFIRMED
            + "\nTime: 10:52:13",
        ),
        (
            "placesmartorder",
            ANALYZE_EXIT,
            {"status": "error", "message": BUSY, "mode": "analyze"},
            "*Exit not sent*\n" + ANALYZE + "RELIANCE (NSE, CNC)\n" + BUSY + "\nTime: 10:52:13",
        ),
        (
            "closeposition",
            LIVE_EXIT,
            {"status": "error", "message": "UDAPI100500: order_type is invalid"},
            "*Exit not sent*\n" + LIVE + "RELIANCE (NSE, CNC)\nUDAPI100500: order\\_type is invalid"
            "\nTime: 10:52:13",
        ),
        (
            "placesmartorder",
            ANALYZE_EXIT,
            {
                "status": "success",
                "message": "No OpenPosition Found. Not placing Exit order.",
                "mode": "analyze",
            },
            "*No exit sent*\n" + ANALYZE + "RELIANCE (NSE, CNC): no position was open, so "
            "nothing was sent.\nTime: 10:52:13",
        ),
    ],
    ids=[
        "live, sold 1",
        "analyze, sold 1 (the owner's RELIANCE)",
        "a short covered",
        "what was sent not known",
        "sliced",
        "not confirmed",
        "refused",
        "refused, its reason kept whole in Markdown",
        "nothing was open",
    ],
)
def test_the_app_s_exit_says_what_it_sent(alert, order_type, order_data, response, text):
    message = alert(order_type, order_data, response)
    assert message == text
    assert "Quantity: 0" not in message and "Position Size" not in message
    assert "UI Exit Position" not in message


# -- Any other smart order to a position size of 0 ----------------------------------------------

TV_EXIT = {
    "strategy": "Nifty breakout",
    "symbol": "NIFTY27OCT2625900CE",
    "action": "BUY",
    "exchange": "NFO",
    "pricetype": "MARKET",
    "product": "MIS",
    "quantity": "0",
    "position_size": "0",
}


def _row_of(quantity, product="I"):
    """SUDARSHAN M6.9: a raw positions row of the quantity held, whose day figures agree with an
    empty order book (the sizing of an exit reads the row, then the order book)."""
    row = {
        "quantity": int(quantity),
        "instrument_token": "NSE_EQ|1",
        "product": product,
        "day_buy_quantity": 0,
        "day_sell_quantity": 0,
    }
    return lambda *args: [row]


def _smart(
    lines: str,
    order_id: str | None = "251027000000456",
    mode: str = LIVE,
    title: str = "Smart Order Placed",
) -> str:
    tail = f"\nOrder ID: `{order_id}`" if order_id else ""
    return (
        f"*{title}*\nStrategy: *Nifty breakout*\n"
        + mode
        + "Symbol: NIFTY 27 OCT 25900 CE\n"
        + lines
        + "\nExchange: NFO"
        + tail
        + "\nTime: 10:52:13"
    )


@pytest.mark.parametrize(
    ("order_data", "response", "text"),
    [
        (
            TV_EXIT,
            {"status": "success", "orderid": "251027000000456", "sent": {**SOLD_1, "quantity": 65}},
            _smart("Action: SELL 65 to close"),
        ),
        (
            TV_EXIT,
            {"status": "success", "orderid": "251027000000456"},
            _smart("Action: to close the position"),
        ),
        (
            {**TV_EXIT, "quantity": "65"},  # flat, so a fresh order of what the request asked
            {
                "status": "success",
                "orderid": "251027000000456",
                "sent": {"action": "BUY", "quantity": 65, "closes": False},
            },
            _smart("Action: BUY 65"),
        ),
        (
            TV_EXIT,
            {"status": "success", "message": "Positions Already Matched. No Action needed."},
            _smart(
                "Action: nothing sent\nPositions Already Matched. No Action needed.",
                order_id="N/A",
                title="Smart order not sent",
            ),
        ),
        (
            {**TV_EXIT, "quantity": "65", "position_size": "65"},  # E59: long already, told again
            {"status": "success", "message": "Positions Already Matched. No Action needed."},
            _smart(
                "Action: nothing sent\nPositions Already Matched. No Action needed.",
                order_id="N/A",
                title="Smart order not sent",
            ),
        ),
    ],
    ids=["closed", "sent not known", "flat: a fresh order", "nothing sent", "already at 65"],
)
def test_a_smart_order_never_shows_the_placeholders_nor_an_order_that_did_not_go(
    alert, order_data, response, text
):
    message = alert("placesmartorder", order_data, response)
    assert message == text
    assert "Action: BUY\n" not in message and "Quantity: 0" not in message


@pytest.mark.parametrize(
    ("response", "lines"),
    [
        (
            {
                "status": "error",
                "mode": "analyze",
                "message": "Cannot place MARKET order for NIFTY27OCT2625900CE - unable to fetch "
                "current price.",
            },
            "Action: nothing sent\nCannot place MARKET order for NIFTY27OCT2625900CE - unable to "
            "fetch current price.",
        ),
        (
            {
                "status": "error",
                "message": "An exit for NIFTY 25900 CE is already on its way (sent 10:52:13).",
            },
            "Action: nothing sent\nAn exit for NIFTY 25900 CE is already on its way (sent "
            "10:52:13).",
        ),
        (
            {"status": "error", "message": NOT_CONFIRMED, "not_confirmed": True},
            "Action: to close the position\n" + NOT_CONFIRMED,
        ),
        (
            {"status": "error", "message": NOT_CONFIRMED, "not_confirmed": True, "sent": SOLD_1},
            "Action: SELL 1 to close\n" + NOT_CONFIRMED,
        ),
    ],
    ids=[
        "refused by the sandbox",
        "its exit already on its way",
        "not confirmed",
        "not confirmed, sent known",
    ],
)
def test_a_smart_exit_that_sent_nothing_says_so_and_why(alert, response, lines):
    """The review's LOW-4: a refused one read "Action: to close the position", with no reason;
    and its title said "Placed" (the second review's MEDIUM-6)."""
    message = alert("placesmartorder", TV_EXIT, response)
    mode = ANALYZE if response.get("mode") == "analyze" else LIVE
    went = response.get("not_confirmed")
    title = "Smart order not confirmed" if went else "Smart order not sent"
    assert message == _smart(lines, order_id=None, mode=mode, title=title)


def test_what_was_sent_with_no_quantity_reads_as_to_close(alert):
    """An answer saying it sent 0 says nothing true about what went: never "SELL 0 to close"."""
    response = {
        "status": "success",
        "orderid": "251027000000456",
        "sent": {**SOLD_1, "quantity": 0},
    }
    assert alert("placesmartorder", TV_EXIT, response) == _smart("Action: to close the position")
    response = {
        "status": "success",
        "orderid": "251027000000125",
        "sent": {**SOLD_1, "quantity": 0},
    }
    message = alert("closeposition", LIVE_EXIT, response)
    assert "RELIANCE (NSE, CNC), to close the position\n" in message


def test_a_sliced_exit_names_its_first_five_orders(alert):
    ids = [f"25102700000013{n}" for n in range(7)]
    response = {"status": "success", "orderid": ids[0], "orderids": ids, "sent": SOLD_1}
    message = alert("closeposition", LIVE_EXIT, response)
    assert "Order IDs: " + ", ".join(f"`{each}`" for each in ids[:5]) + "\n" in message
    assert ids[5] not in message and ids[6] not in message


def test_a_short_target_is_not_an_exit(alert):
    """Position size -65 goes short: upstream's lines, as for any other size."""
    message = alert(
        "placesmartorder",
        {**TV_EXIT, "action": "SELL", "quantity": "65", "position_size": "-65"},
        {"status": "success", "orderid": "251027000000458"},
    )
    assert "Action: SELL\nQuantity: 65\nPosition Size: -65\n" in message
    assert "to close" not in message


def test_markdown_in_a_reason_is_kept_whole(alert):
    reason = "UDAPI100500 [order_type]: *invalid*"
    message = alert("closeposition", LIVE_EXIT, {"status": "error", "message": reason})
    assert "UDAPI100500 \\[order\\_type]: \\*invalid\\*" in message


def test_the_app_s_exit_that_broke_in_the_sandbox_says_the_app_s_sentence(alert, monkeypatch):
    """The review's LOW-4: it said "Error placing smart order: (sqlite3.OperationalError) ..."."""
    import services.sandbox_service as sandbox_service

    def broken(user_id):
        raise RuntimeError("(sqlite3.OperationalError) database is locked")

    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: "owner")
    monkeypatch.setattr(sandbox_service, "PositionManager", broken)
    ok, answer, code = sandbox_service.sandbox_place_smart_order(dict(ANALYZE_EXIT), "key", {})
    assert (ok, code) == (False, 500)
    assert answer == {
        "status": "error",
        "message": NOT_CONFIRMED,
        "not_confirmed": True,
        "mode": "analyze",
    }
    message = alert("placesmartorder", ANALYZE_EXIT, answer)
    assert message == (
        "*Exit not confirmed*\n"
        + ANALYZE
        + "RELIANCE (NSE, CNC), to close the position\n"
        + NOT_CONFIRMED
        + "\nTime: 10:52:13"
    )
    # Any other smart order says the order, not an exit; and a close-all that broke, Exit all.
    _, answer, _ = sandbox_service.sandbox_place_smart_order(
        {**ANALYZE_EXIT, "position_size": "5"}, "key", {}
    )
    assert answer["message"].startswith("This order is not confirmed: it may have gone through.")
    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", broken)
    _, answer, code = sandbox_service.sandbox_close_position({}, "key", {})
    assert (code, answer["not_confirmed"]) == (500, True)
    assert answer["message"].startswith("Exit all is not confirmed: some exits may have gone")
    _, answer, _ = sandbox_service.sandbox_close_position({"symbol": "SBIN"}, "key", {})
    assert answer["message"] == NOT_CONFIRMED
    assert "sqlite3" not in str(answer)


# The sandbox's managers catch their own errors and answer with the exception's words, which
# passed straight on to the phone and Telegram: these drive those catches themselves.
LOCKED = "(sqlite3.OperationalError) database is locked"
POSITION_NOT_READ = (
    "OpenAlgo could not read your open position from the sandbox, so no order was sent. Check "
    "your positions and try again."
)
POSITIONS_NOT_READ = (
    "Nothing was sent: the positions could not be read from the sandbox. Check Positions and "
    "try again."
)


def _locked(*args, **kwargs):
    raise RuntimeError(LOCKED)


def _sandbox_holding(monkeypatch, *rows):
    """The sandbox service for the owner, its positions read showing ``rows``."""
    import services.sandbox_service as sandbox_service
    from sandbox.position_manager import PositionManager

    class Holding(PositionManager):
        def get_open_positions(self, update_mtm=True):
            return True, {"status": "success", "data": [dict(row) for row in rows]}, 200

    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: "owner")
    monkeypatch.setattr(sandbox_service, "PositionManager", Holding)
    return sandbox_service


RELIANCE_LONG_1 = {"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC", "quantity": 1}


def test_the_sandbox_s_exit_all_leaves_shares_sold_out_of_the_holdings_alone(monkeypatch):
    """E58: it bought them back, which Exit all in Live never does. A delivery position bought
    today, an intraday short of shares and a short contract are closed as before."""
    sold = {"symbol": "GOLDBEES", "exchange": "NSE", "product": "CNC", "quantity": -40}
    others = [
        RELIANCE_LONG_1,
        {"symbol": "SBIN", "exchange": "NSE", "product": "MIS", "quantity": -10},
        {"symbol": "NIFTY28OCT2525000CE", "exchange": "NFO", "product": "NRML", "quantity": -65},
    ]
    closed = []

    def held(*rows):
        service = _sandbox_holding(monkeypatch, *rows)
        monkeypatch.setattr(
            service.PositionManager,
            "close_position",
            lambda self, *what: (closed.append(what), (True, {}, 200))[1],
        )
        return service.sandbox_close_position({}, "key", {})

    ok, answer, code = held(sold, *others)
    assert (ok, code, answer["closed_positions"]) == (True, 200, 3)
    assert closed == [(row["symbol"], row["exchange"], row["product"]) for row in others]
    closed.clear()
    # E61: with none open, a position closed today beside it included, it does not say "closed".
    for rows in ((sold,), (sold, {**RELIANCE_LONG_1, "quantity": 0})):
        ok, answer, code = held(*rows)
        assert (ok, code, answer["message"]) == (True, 200, "No open positions to close")
    assert closed == []


def test_an_exit_the_sandbox_s_order_manager_broke_on_is_not_confirmed(alert, monkeypatch):
    """Its catch answered "Error placing order: (sqlite3...)", and the order may have been saved
    before it broke, so an Exit not sent was the wrong title as well as the wrong words."""
    from sandbox.order_manager import OrderManager

    sandbox_service = _sandbox_holding(monkeypatch, RELIANCE_LONG_1)
    monkeypatch.setattr(OrderManager, "_validate_order", _locked)
    ok, answer, code = sandbox_service.sandbox_place_smart_order(dict(ANALYZE_EXIT), "key", {})
    assert (ok, code) == (False, 500)
    assert answer == {
        "status": "error",
        "message": NOT_CONFIRMED,
        "not_confirmed": True,
        "mode": "analyze",
        "sent": SOLD_1,
    }
    assert alert("placesmartorder", ANALYZE_EXIT, answer) == (
        "*Exit not confirmed*\n"
        + ANALYZE
        + "RELIANCE (NSE, CNC), sell 1 to close\n"
        + NOT_CONFIRMED
        + "\nTime: 10:52:13"
    )
    # A smart order to another size is an order, not an exit.
    _, answer, _ = sandbox_service.sandbox_place_smart_order(
        {**ANALYZE_EXIT, "quantity": "5", "position_size": "5"}, "key", {}
    )
    assert answer["message"].startswith("This order is not confirmed: it may have gone through.")
    assert answer["sent"] == {"action": "BUY", "quantity": 4, "closes": False}


def test_a_fresh_order_at_position_size_0_the_sandbox_broke_on_is_an_order(monkeypatch):
    """Flat, to a size of 5 (TradingView's entry): it opens a position, so it is not an exit that
    may have gone."""
    from sandbox.order_manager import OrderManager

    sandbox_service = _sandbox_holding(monkeypatch)
    monkeypatch.setattr(OrderManager, "_validate_order", _locked)
    _, answer, code = sandbox_service.sandbox_place_smart_order(
        {**ANALYZE_EXIT, "quantity": "5", "position_size": "5"}, "key", {}
    )
    assert (code, answer["not_confirmed"]) == (500, True)
    assert answer["message"].startswith("This order is not confirmed: it may have gone through.")
    assert answer["sent"] == {"action": "BUY", "quantity": 5, "closes": False}


def test_a_refusal_by_the_sandbox_s_order_manager_is_passed_on_as_it_is(monkeypatch):
    """Its 4xx says the app's own reason, and nothing was saved: not marked, not reworded."""
    from sandbox.order_manager import OrderManager

    sandbox_service = _sandbox_holding(monkeypatch, RELIANCE_LONG_1)
    reason = "Quantity must be in multiples of lot size 65"
    monkeypatch.setattr(OrderManager, "_validate_order", lambda self, data: (False, reason))
    ok, answer, code = sandbox_service.sandbox_place_smart_order(dict(ANALYZE_EXIT), "key", {})
    assert (ok, code) == (False, 400)
    assert answer == {"status": "error", "message": reason, "mode": "analyze"}


def test_a_sandbox_positions_read_that_broke_sends_nothing_and_says_so(alert, monkeypatch):
    """Its catch answered "Error getting positions: (sqlite3...)" with a 500, which the phone
    holds as an exit that may have gone: nothing went, so it is a refusal in the app's words."""
    import sandbox.position_manager as position_module
    import services.sandbox_service as sandbox_service

    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: "owner")
    monkeypatch.setattr(position_module, "last_session_expiry_utc", _locked)
    ok, answer, code = sandbox_service.sandbox_place_smart_order(dict(ANALYZE_EXIT), "key", {})
    assert (ok, code) == (False, 424)
    assert answer == {"status": "error", "message": POSITION_NOT_READ, "mode": "analyze"}
    assert alert("placesmartorder", ANALYZE_EXIT, answer) == (
        "*Exit not sent*\n"
        + ANALYZE
        + "RELIANCE (NSE, CNC)\n"
        + POSITION_NOT_READ
        + "\nTime: 10:52:13"
    )
    ok, answer, code = sandbox_service.sandbox_close_position({}, "key", {})
    assert (ok, code) == (False, 424)
    assert answer == {"status": "error", "message": POSITIONS_NOT_READ, "mode": "analyze"}
    assert alert("closeposition", {"strategy": "TV"}, answer) == (
        "*Exit all not sent*\nStrategy: *TV*\n" + ANALYZE + POSITIONS_NOT_READ + "\nTime: 10:52:13"
    )


def test_a_sandbox_close_of_one_position_that_broke_is_not_confirmed(monkeypatch):
    """Flow's close node in Analyze mode (item 10): the close broke in the order manager's catch
    or its own, possibly after the exit was saved. No position is still its own 404."""
    import sandbox.position_manager as position_module
    from sandbox.order_manager import OrderManager

    sandbox_service = _sandbox_holding(monkeypatch)
    held = {"row": SimpleNamespace(quantity=10), "read_breaks": False}

    class Rows:  # SandboxPositions.query, for the one position asked for
        def filter_by(self, **where):
            if held["read_breaks"]:
                _locked()
            return self

        def populate_existing(self):
            return self

        def first(self):
            return held["row"]

    monkeypatch.setattr(position_module, "SandboxPositions", SimpleNamespace(query=Rows()))
    monkeypatch.setattr(OrderManager, "_validate_order", _locked)
    close = {"symbol": "SBIN", "exchange": "NSE", "product": "MIS"}
    unconfirmed = {
        "status": "error",
        "message": NOT_CONFIRMED,
        "not_confirmed": True,
        "mode": "analyze",
    }
    assert sandbox_service.sandbox_close_position(dict(close), "key", {}) == (
        False,
        unconfirmed,
        500,
    )
    held["read_breaks"] = True  # its own catch: "Error closing position: (sqlite3...)"
    assert sandbox_service.sandbox_close_position(dict(close), "key", {}) == (
        False,
        unconfirmed,
        500,
    )
    held.update(row=None, read_breaks=False)
    assert sandbox_service.sandbox_close_position(dict(close), "key", {}) == (
        False,
        {"status": "error", "message": "No open position found for SBIN", "mode": "analyze"},
        404,
    )


def test_every_other_smart_order_keeps_its_layout(alert):
    message = alert(
        "placesmartorder",
        {**TV_EXIT, "quantity": "65", "position_size": "65"},
        {
            "status": "success",
            "orderid": "251027000000457",
            "sent": {"action": "BUY", "quantity": 65, "closes": False},
        },
    )
    assert message == (
        "*Smart Order Placed*\nStrategy: *Nifty breakout*\n"
        + LIVE
        + "Symbol: NIFTY 27 OCT 25900 CE\nAction: BUY\nQuantity: 65\nPosition Size: 65\n"
        "Exchange: NFO\nOrder ID: `251027000000457`\nTime: 10:52:13"
    )


# -- What was sent comes from where the order is sized, and never into an answer ----------------


@pytest.fixture
def upstox_book(monkeypatch):
    """Upstox's order module over a book holding RELIANCE long 1 (CNC); records what is placed."""
    from broker.upstox.api import order_api as upstox

    placed = []

    class Answer:
        status = 200
        status_code = 200

    monkeypatch.setattr(upstox, "_position_rows", _row_of(1, "D"))  # CNC
    monkeypatch.setattr(upstox, "get_br_symbol", lambda symbol, exchange: symbol)

    def place_order_api(data, auth):
        placed.append((data["action"], data["quantity"]))
        return (
            Answer(),
            {"status": "success", "data": {"order_id": "251027000000123"}},
            "251027000000123",
        )

    monkeypatch.setattr(upstox, "place_order_api", place_order_api)
    return upstox, placed


def test_upstox_s_smart_order_says_what_it_sent(upstox_book):
    upstox, placed = upstox_book
    exit_order = {"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC", "action": "BUY"}
    res, answer, orderid = upstox.place_smartorder_api(
        {**exit_order, "quantity": "0", "position_size": "0"}, "token"
    )
    assert placed == [("SELL", "1")]
    assert answer["sent"] == {"action": "SELL", "quantity": 1, "closes": True}
    assert orderid == "251027000000123"


def test_upstox_s_fresh_order_from_flat_says_it_opened(upstox_book, monkeypatch):
    upstox, placed = upstox_book
    monkeypatch.setattr(upstox, "get_open_position", lambda *args: "0")  # flat, then to a size of 5
    order = {"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC", "action": "buy"}
    _, answer, _ = upstox.place_smartorder_api(
        {**order, "quantity": "5", "position_size": "5"}, "t"
    )
    assert placed == [("BUY", "5")]
    assert answer["sent"] == {"action": "BUY", "quantity": 5, "closes": False}


def test_upstox_s_smart_order_to_a_new_size_is_no_close(upstox_book, monkeypatch):
    upstox, placed = upstox_book
    monkeypatch.setattr(upstox, "get_open_position", lambda *args: "0")  # a sized order
    order = {"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC", "action": "BUY"}
    _, answer, _ = upstox.place_smartorder_api(
        {**order, "quantity": "0", "position_size": "5"}, "t"
    )
    assert placed == [("BUY", "5")]
    assert answer["sent"] == {"action": "BUY", "quantity": 5, "closes": False}


def test_the_sandbox_s_smart_order_says_what_it_sent():
    from services.sandbox_service import _place_smart_order_locked

    class Book:
        @staticmethod
        def get_open_positions():
            row = {"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC", "quantity": 1}
            return True, {"data": [row]}, 200

    class Orders:
        placed = []

        def place_order(self, data):
            self.placed.append((data["action"], data["quantity"]))
            return True, {"status": "success", "orderid": "26102710521301", "mode": "analyze"}, 200

    orders_ = Orders()
    ok, answer, code = _place_smart_order_locked(
        Book(), orders_, {**ANALYZE_EXIT}, "RELIANCE", "NSE", "CNC", 0, 0
    )
    assert (ok, code, orders_.placed) == (True, 200, [("SELL", 1)])
    assert answer["sent"] == {"action": "SELL", "quantity": 1, "closes": True}
    # To a new size it adds, and says it closes nothing.
    ok, answer, code = _place_smart_order_locked(
        Book(), orders_, {**ANALYZE_EXIT, "position_size": "3"}, "RELIANCE", "NSE", "CNC", 3, 0
    )
    assert orders_.placed[-1] == ("BUY", 2)
    assert answer["sent"] == {"action": "BUY", "quantity": 2, "closes": False}


@pytest.fixture
def published(monkeypatch):
    import services.place_smart_order_service as smart_service

    seen = []
    monkeypatch.setattr(smart_service.bus, "publish", lambda event: seen.append(event))
    return seen


def test_the_smart_order_service_takes_it_out_of_the_answer_in_analyze_mode(published, monkeypatch):
    import services.place_smart_order_service as smart_service
    import services.sandbox_service as sandbox_service

    monkeypatch.setattr(smart_service, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(
        sandbox_service,
        "sandbox_place_smart_order",
        lambda order_data, api_key, original_data: (
            True,
            {"status": "success", "orderid": "26102710521301", "mode": "analyze", "sent": SOLD_1},
            200,
        ),
    )
    order = {**ANALYZE_EXIT, "apikey": "key"}
    ok, answer, code = smart_service.place_smart_order_with_auth(dict(order), "", "upstox", order)
    assert (ok, code) == (True, 200)
    assert answer == {"status": "success", "orderid": "26102710521301", "mode": "analyze"}
    [event] = published
    assert event.response_data["sent"] == SOLD_1


def test_the_smart_order_service_takes_it_out_of_the_answer_live(published, monkeypatch):
    import services.place_smart_order_service as smart_service

    class Answer:
        status = 200

    monkeypatch.setattr(smart_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(
        smart_service,
        "import_broker_module",
        lambda broker: type(
            "Upstox",
            (),
            {
                "place_smartorder_api": staticmethod(
                    lambda data, auth: (
                        Answer(),
                        {"status": "success", "sent": {**SOLD_1, "quantity": 65}},
                        "251027000000456",
                    )
                )
            },
        ),
    )
    order = {**TV_EXIT, "apikey": "key"}
    ok, answer, code = smart_service.place_smart_order_with_auth(
        dict(order), "tok", "upstox", order
    )
    assert (ok, code, answer) == (True, 200, {"status": "success", "orderid": "251027000000456"})
    [event] = published
    assert event.response_data["sent"] == {**SOLD_1, "quantity": 65}


def test_the_app_s_live_exit_tells_its_alert_and_not_the_phone(alert, monkeypatch):
    from flask import Flask

    import database.settings_db as settings_db
    from database.latency_db import init_latency_db
    from utils.event_bus import bus

    init_latency_db()
    monkeypatch.setattr(session_utils, "is_session_valid", lambda: True)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: "token")
    monkeypatch.setattr(orders, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", lambda user: "key")
    published = []
    monkeypatch.setattr(bus, "publish", lambda event: published.append(event))

    class Answer:
        status = 200

    monkeypatch.setattr(
        orders,
        "dynamic_import",
        lambda broker, module, names: {
            "place_smartorder_api": lambda data, auth: (
                Answer(),
                {"status": "success", "sent": SOLD_1},
                "251027000000123",
            ),
            "_position_rows": _row_of(1),
        },
    )
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(orders.orders_bp)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user"] = "owner"
        sess["broker"] = "upstox"
    answer = client.post(
        "/close_position", json={"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC"}
    )
    assert answer.status_code == 200
    assert "sent" not in answer.get_json()  # the phone's answer is as it was
    [event] = published
    assert event.api_type == "closeposition"
    assert event.response_data["sent"] == SOLD_1
    message = alert(event.api_type, event.request_data, event.response_data)
    assert message == (
        "*Exit sent*\n" + LIVE + "RELIANCE (NSE, CNC), sell 1 to close\n"
        "Order ID: `251027000000123`\nTime: 10:52:13"
    )


def test_the_owner_s_analyze_mode_exit_from_the_route_to_the_alert(alert, monkeypatch):
    """The route's own request, through the smart order service and the sandbox, to the words."""
    from flask import Flask

    import database.settings_db as settings_db
    import services.order_router_service as order_router
    import services.place_smart_order_service as smart_service
    import services.sandbox_service as sandbox_service
    from database.latency_db import init_latency_db
    from database.order_mode import OrderMode
    from utils.event_bus import bus

    init_latency_db()
    monkeypatch.setattr(session_utils, "is_session_valid", lambda: True)
    monkeypatch.setattr(orders, "get_auth_token", lambda user: "token")
    monkeypatch.setattr(orders, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(settings_db, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(smart_service, "get_analyze_mode", lambda: True)
    monkeypatch.setattr(orders, "get_api_key_for_tradingview", lambda user: "key")
    monkeypatch.setattr(order_router, "order_mode_for_api_key", lambda key: OrderMode.AUTO)
    monkeypatch.setattr(smart_service, "get_auth_token_broker", lambda key: ("token", "upstox"))
    asked = []

    def sandbox(order_data, api_key, original_data):
        asked.append(dict(order_data))
        return (
            True,
            {"status": "success", "orderid": "26102710521301", "mode": "analyze", "sent": SOLD_1},
            200,
        )

    monkeypatch.setattr(sandbox_service, "sandbox_place_smart_order", sandbox)
    published = []
    monkeypatch.setattr(bus, "publish", lambda event: published.append(event))
    app = Flask(__name__)
    app.secret_key = "test"
    app.register_blueprint(orders.orders_bp)
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user"] = "owner"
        sess["broker"] = "upstox"

    answer = client.post(
        "/close_position", json={"symbol": "RELIANCE", "exchange": "NSE", "product": "CNC"}
    )
    assert answer.status_code == 200
    assert "sent" not in answer.get_json()
    assert asked[0]["position_size"] == "0"
    [event] = published
    message = alert(event.api_type, event.request_data, event.response_data)
    assert message == (
        "*Exit sent*\n" + ANALYZE + "RELIANCE (NSE, CNC), sell 1 to close\n"
        "Order ID: `26102710521301`\nTime: 10:52:13"
    )


# -- A refusal nobody else hears of is told on Telegram (the second review's MEDIUM-6) ---------


def _router_with_channels_on(monkeypatch, enabled=True):
    """Upstream's alert router (it replaced subscribers/telegram_subscriber.py) with every
    channel switched on or off, and no group chosen: a refusal's alert follows the switch."""
    from services.alerts import router, settings

    monkeypatch.setattr(
        router,
        "settings_for",
        lambda channel: settings.ChannelSettings(enabled=enabled, categories=frozenset()),
    )
    return router


def test_the_telegram_subscriber_tells_only_a_failure_marked_as_sending_nothing(monkeypatch):
    """Upstream sends nothing for a failed order, and that stays so for every other failure. A
    failure marked nothing_sent is an alert of its own (M6.8, services.alerts.router.NOTHING_SENT),
    handed to Telegram alone with the arguments the old subscriber passed, and to nobody while
    Telegram is switched off on the alerts page."""
    import services.telegram_alert_service as alert_module
    from events import OrderFailedEvent
    from services.alerts.registry import CHANNELS
    from subscribers import alert_subscriber

    router = _router_with_channels_on(monkeypatch)
    told = []
    monkeypatch.setattr(
        alert_module.telegram_alert_service,
        "send_order_alert",
        lambda *args, username=None: told.append(args),
    )

    def failed(response):
        return OrderFailedEvent(
            mode="live",
            api_type="placesmartorder",
            request_data=dict(TV_EXIT),
            response_data=response,
            api_key="key",
        )

    assert router.alert_for(failed({"status": "error", "message": "margin"})) is None
    assert (
        router.alert_for(failed({"status": "error", "message": "x", "nothing_sent": "yes"})) is None
    )
    assert router.alert_for(failed(None)) is None
    marked = {"status": "error", "message": "busy", "nothing_sent": True}
    raised = router.alert_for(failed(marked))
    assert raised is not None and raised.category == router.NOTHING_SENT
    assert [channel.name for channel in router.receivers(raised.category, CHANNELS)] == ["telegram"]
    alert_subscriber.deliver_alert(raised)
    assert told == [("placesmartorder", TV_EXIT, marked, "key")]
    _router_with_channels_on(monkeypatch, enabled=False)
    assert router.receivers(raised.category, CHANNELS) == []


def test_a_tradingview_exit_the_guard_refused_is_told_on_telegram(alert, published, monkeypatch):
    """The phone's exit went; TradingView's exit for the position a moment later sends nothing.
    Its failure was heard by nobody: its alert now says nothing was sent, and why."""
    import broker.upstox.api.order_api as upstox
    import services.place_smart_order_service as smart_service
    from sudarshan.books import exit_guard

    monkeypatch.setattr(smart_service, "get_analyze_mode", lambda: False)
    monkeypatch.setattr(smart_service, "import_broker_module", lambda broker: upstox)
    monkeypatch.setattr(upstox, "_position_rows", _row_of(65))
    placed = []
    monkeypatch.setattr(upstox, "place_order_api", lambda data, auth: placed.append(data))
    exit_guard.exit_placed("live", "NFO", "NIFTY27OCT2625900CE", "MIS")  # the phone's, just now
    order = {**TV_EXIT, "apikey": "key"}
    ok, answer, code = smart_service.place_smart_order_with_auth(
        dict(order), "tok", "upstox", order
    )
    assert (ok, code, placed) == (False, 409, [])
    assert answer["message"].startswith("An exit for NIFTY 25900 CE is already on its way (sent ")
    assert "nothing_sent" not in answer  # the API's answer is as it was
    [event] = published
    assert event.response_data == {**answer, "nothing_sent": True}
    message = alert("placesmartorder", event.request_data, event.response_data)
    assert message == _smart(
        "Action: nothing sent\n" + answer["message"], order_id=None, title="Smart order not sent"
    )


# -- "Order Placed" says a contract in words (v0.24.0 left open) ---------------------------------

PLACED = {
    "strategy": "Nifty breakout",
    "exchange": "NFO",
    "symbol": "NIFTY27OCT2625900CE",
    "action": "BUY",
    "product": "MIS",
    "pricetype": "MARKET",
    "quantity": "65",
}


def _placed(symbol_line: str, exchange: str = "NFO", order_id: str = "251027000000458") -> str:
    return (
        "*Order Placed*\nStrategy: *Nifty breakout*\n" + LIVE + symbol_line + "\nAction: BUY\n"
        f"Quantity: 65\nPrice Type: MARKET\nExchange: {exchange}\nProduct: MIS\n"
        f"Order ID: `{order_id}`\nTime: 10:52:13"
    )


def test_an_order_placed_says_its_contract_in_words(alert):
    """The line read "Symbol: `NIFTY27OCT2625900CE`" (fails on the old code), where the fill line
    that follows it on Telegram says "NIFTY 27 OCT 25900 CE". Only that line changes."""
    message = alert("placeorder", PLACED, {"status": "success", "orderid": "251027000000458"})
    assert message == _placed("Symbol: NIFTY 27 OCT 25900 CE")
    future = {**PLACED, "symbol": "BANKNIFTY29DEC26FUT"}
    message = alert("placeorder", future, {"status": "success", "orderid": "251027000000458"})
    assert message == _placed("Symbol: BANKNIFTY 29 DEC FUT")
    next_year = {**PLACED, "symbol": "NIFTY28JAN2725900CE"}
    message = alert("placeorder", next_year, {"status": "success", "orderid": "251027000000458"})
    assert message == _placed("Symbol: NIFTY 28 JAN 2027 25900 CE")


@pytest.mark.parametrize(
    ("order_type", "more", "answer"),
    [
        ("placeorder", {}, {"orderid": "1"}),
        ("placesmartorder", {"position_size": "65"}, {"orderid": "1"}),
        ("splitorder", {}, {"results": [{"status": "success", "orderid": "1"}]}),
        ("modifyorder", {"orderid": "1", "price": "90"}, {}),
        ("closeposition", {}, {"orderid": "1"}),  # Flow's node, or a strategy's own close
    ],
)
def test_every_alert_that_names_one_instrument_says_a_contract_in_words(
    alert, order_type, more, answer
):
    """E31 (v0.29.2): one evening's messages read "NIFTY 29 DEC 25300 CE" and "NIFTY29DEC2625300CE"
    of the same option. A share keeps its symbol, set apart as before."""
    success = {"status": "success", **answer}
    assert "Symbol: NIFTY 27 OCT 25900 CE\n" in alert(order_type, {**PLACED, **more}, success)
    share = {**PLACED, **more, "symbol": "M_M", "exchange": "NSE"}
    assert "Symbol: `M_M`\n" in alert(order_type, share, success)
    # An outside program's typing slip never ends the code early: Telegram would refuse the message.
    assert "Symbol: `M_M`\n" in alert(order_type, {**share, "symbol": "M`_M"}, success)


@pytest.mark.parametrize(
    ("order_type", "listed", "contract", "share"),
    [
        ("basketorder", True, "[OK] NIFTY 27 OCT 25900 CE: 1\n", "[OK] M_M: 1\n"),
        ("optionsmultiorder", True, "[OK] NIFTY 27 OCT 25900 CE BUY → 1\n", "[OK] `M_M` BUY → 1\n"),
        ("optionsorder", True, "[OK] NIFTY 27 OCT 25900 CE BUY → 1\n", "[OK] `M_M` BUY → 1\n"),
        ("optionsorder", False, "Symbol: NIFTY 27 OCT 25900 CE\n", "Symbol: `M_M`\n"),
    ],
)
def test_and_so_does_every_alert_that_lists_its_orders(alert, order_type, listed, contract, share):
    """E31: a basket, an option by its strike, and legs placed together."""
    for symbol, line in ((PLACED["symbol"], contract), ("M_M", share)):
        order = {"symbol": symbol, "action": "BUY", "status": "success", "orderid": "1"}
        answer = {"status": "success", **({"results": [order]} if listed else order)}
        asked = {"strategy": "Nifty breakout", "underlying": "NIFTY", "action": "BUY"}
        assert line in alert(order_type, asked, answer), symbol


def test_a_share_keeps_its_symbol_as_it_was(alert):
    share = {**PLACED, "symbol": "RELIANCE", "exchange": "NSE"}
    message = alert("placeorder", share, {"status": "success", "orderid": "251027000000458"})
    assert message == _placed("Symbol: `RELIANCE`", exchange="NSE")


# -- E59: an order the sandbox refused, or did not confirm ---------------------------------------

ENTRY = {
    "strategy": "Nifty breakout", "symbol": "NIFTY27OCT2625900CE", "exchange": "NFO",
    "action": "BUY", "quantity": "65", "pricetype": "MARKET", "product": "MIS",
}  # fmt: skip
SHORT_OF_FUNDS = "You need ₹1,20,000 more in the sandbox for this order. Nothing was sent."
BROKE = (
    "This order is not confirmed: it may have gone through. Check Orders before sending it again."
)


@pytest.mark.parametrize(
    ("order_type", "extra", "answer", "title"),
    [
        ("placeorder", {}, {}, "Order not sent"),
        ("placeorder", {}, {"orderid": "26102700000001"}, "Order rejected"),
        ("placeorder", {}, {"message": BROKE}, "Order not confirmed"),
        ("placesmartorder", {"position_size": "65"}, {}, "Smart order not sent"),
        (
            "placesmartorder",
            {"position_size": "65"},
            {"message": BROKE, "not_confirmed": True},
            "Smart order not confirmed",
        ),
        ("splitorder", {}, {}, "Split order not sent"),
        ("optionsorder", {}, {}, "Options order not sent"),
    ],
)
def test_an_order_the_sandbox_refused_is_never_called_placed(
    alert, order_type, extra, answer, title
):
    """A refusal in Analyze mode comes on the placed orders' own event. Its alert said "Order Placed"
    with "Error:" in its last line, and a strategy's smart order "Smart Order Placed" with no word
    of the refusal at all."""
    response = {"status": "error", "message": SHORT_OF_FUNDS, "mode": "analyze", **answer}
    message = alert(order_type, {**ENTRY, **extra}, response)
    assert message == (
        f"*{title}*\nStrategy: *Nifty breakout*\n"
        + ANALYZE
        + "Symbol: NIFTY 27 OCT 25900 CE\nAsked: BUY 65\nExchange: NFO\n"
        + response["message"]
        + "\nTime: 10:52:13"
    )


def test_orders_with_their_own_results_and_every_success_keep_their_alert(alert):
    """Control: a split whose parts were each answered says so part by part."""
    parts = {"status": "error", "mode": "analyze", "total_quantity": 130, "split_size": 65,
             "results": [{"status": "error", "message": "x"}]}  # fmt: skip
    assert "All orders rejected" in alert("splitorder", ENTRY, parts)
    placed = {"status": "success", "mode": "analyze", "orderid": "26102700000001"}
    assert alert("placeorder", ENTRY, placed).startswith("*Order Placed*\n")


def test_only_a_refusal_its_own_alert_tells_of_is_marked_told(monkeypatch):
    """The automation tells the owner of a refusal in Live that no order alert does; the Live service
    says which is which, in the answer's type and in nothing a caller reads."""
    import json

    from services import place_smart_order_service as service
    from sudarshan.books.telegram_words import Told

    said = {"status": "error", "message": "Not sent."}
    order = {**ENTRY, "position_size": "65", "apikey": "key", "price": "0", "trigger_price": "0"}
    for marked in (True, False):
        body = {**said, "nothing_sent": True} if marked else dict(said)
        broker = SimpleNamespace(
            place_smartorder_api=lambda data, auth, body=body: (
                SimpleNamespace(status=403),
                body,
                None,
            )
        )
        events: list = []
        monkeypatch.setattr(service, "import_broker_module", lambda name, broker=broker: broker)
        monkeypatch.setattr(service.bus, "publish", events.append)
        ok, answer, status = service.place_smart_order_with_auth(
            dict(order), "token", "upstox", dict(order), analyze=False
        )
        assert (ok, status, json.loads(json.dumps(answer))) == (False, 403, said)
        assert isinstance(answer, Told) is marked
        assert [e.response_data.get("nothing_sent") for e in events] == [True if marked else None]
