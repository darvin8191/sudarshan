"""The sandbox's own sentences in a trader's words (v0.25.0).

In Analyze mode the sandbox's sentence is the toast's first line, the line after "Error:" on
Telegram and the strategy module's and Flow's log line. It said "Error placing order: <the
exception>", "Cannot modify order in complete status", "Order <id> not found" and "Canceled 3
orders. Failed to cancel 0 orders.". The answers are pinned whole here, so only the message
text changed: every field and status code is as before.

The real sandbox tables and OrderManager run on a throwaway database (this folder's conftest)
with a seeded symbol master and a fixed quote; no test opens a connection.
"""

from __future__ import annotations

import os
from datetime import datetime
from decimal import Decimal

import pytest

from sudarshan.books import sandbox_words

USER = "books-sandbox-words-owner"
SYMBOLS = [
    {"symbol": "SBIN", "brsymbol": "SBIN-EQ", "name": "STATE BANK OF INDIA", "exchange": "NSE",
     "brexchange": "NSE", "token": "3045", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05, "contract_value": 1.0},
]  # fmt: skip
#: Words a trader cannot act on, which no answer here may carry.
DEVELOPER_WORDS = ("Error", "Cannot", "not found", "Canceled", "trigger_price", "Traceback", "boom")

_prepared = False


@pytest.fixture(autouse=True)
def _no_outside_connection(monkeypatch):
    """Nothing here may reach another host: every proxy setting is dropped, and a connect to
    anything but this machine is refused before it is made."""
    import socket

    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def local_only(address) -> None:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"this test may not reach {host}")

    def connect(self, address):
        local_only(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        local_only(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


def test_the_guard_refuses_an_outside_host():
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as outside:
        with pytest.raises(ConnectionRefusedError):
            outside.connect(("1.1.1.1", 443))


def _prepare() -> None:
    global _prepared
    if _prepared:
        return
    from database.sandbox_db import init_db as init_sandbox
    from database.symbol import SymToken
    from database.symbol import db_session as symbols
    from database.symbol import init_db as init_symbols

    init_symbols()
    init_sandbox()
    for spec in SYMBOLS:
        if (
            SymToken.query.filter_by(symbol=spec["symbol"], exchange=spec["exchange"]).first()
            is None
        ):
            symbols.add(SymToken(**spec))
    symbols.commit()
    symbols.remove()
    _prepared = True


def _reset() -> None:
    from database.sandbox_db import (
        SandboxFunds,
        SandboxGTT,
        SandboxHoldings,
        SandboxOrders,
        SandboxPositions,
        SandboxTrades,
        db_session,
    )

    for model in (SandboxOrders, SandboxTrades, SandboxPositions, SandboxHoldings, SandboxGTT):
        model.query.filter_by(user_id=USER).delete()
    SandboxFunds.query.filter_by(user_id=USER).delete()
    capital = Decimal("10000000.00")
    db_session.add(
        SandboxFunds(
            user_id=USER,
            total_capital=capital,
            available_balance=capital,
            used_margin=Decimal("0"),
            realized_pnl=Decimal("0"),
            today_realized_pnl=Decimal("0"),
            unrealized_pnl=Decimal("0"),
            total_pnl=Decimal("0"),
            last_reset_date=datetime.now(),
            reset_count=0,
        )
    )
    db_session.commit()
    db_session.remove()


@pytest.fixture
def manager(monkeypatch):
    """The sandbox's OrderManager for the owner, the market at 800 (a buy limit at 790 rests)."""
    _prepare()
    _reset()
    from sandbox.execution_engine import ExecutionEngine
    from sandbox.order_manager import OrderManager

    monkeypatch.delenv("SUDARSHAN_RISK_GUARD", raising=False)
    quote = {"ltp": 800.0, "bid": 800.0, "ask": 800.0, "high": 880.0, "low": 720.0}
    monkeypatch.setattr(ExecutionEngine, "_fetch_quote", lambda self, symbol, exchange: quote)
    yield OrderManager(USER)
    from database.sandbox_db import db_session

    db_session.remove()


def _place(manager, price_type="LIMIT", price=790.0):
    order = {
        "symbol": "SBIN",
        "exchange": "NSE",
        "action": "BUY",
        "quantity": 10,
        "price": price,
        "trigger_price": 0,
        "price_type": price_type,
        "product": "CNC",
        "strategy": "words",
    }
    ok, answer, code = manager.place_order(order)
    assert (ok, code) == (True, 200), answer
    return answer["orderid"]


def _status(orderid):
    from database.sandbox_db import SandboxOrders, db_session

    db_session.remove()
    return SandboxOrders.query.filter_by(orderid=orderid).first().order_status


def _refused(message: str, code: int):
    return (False, {"status": "error", "message": message, "mode": "analyze"}, code)


def test_an_order_that_ended_says_why_in_words_with_the_same_fields_and_codes(manager):
    resting = _place(manager)
    assert manager.cancel_order(resting)[0]
    # It said "Cannot cancel order in cancelled status" and "Cannot modify order in cancelled
    # status", both 400.
    assert manager.cancel_order(resting) == _refused("This order was already cancelled.", 400)
    assert manager.modify_order(resting, {"quantity": 20}) == _refused(
        "This order was already cancelled, so nothing was changed. Place a new order if you "
        "still want one.",
        400,
    )

    filled = _place(manager, price_type="MARKET", price=0)
    assert _status(filled) == "complete"
    # It said "Cannot modify order in complete status".
    assert manager.modify_order(filled, {"quantity": 20}) == _refused(
        "This order has already filled, so nothing was changed. The fill is in the Trade Book.",
        400,
    )
    assert manager.cancel_order(filled) == _refused(
        "This order has already filled, so it was not cancelled. The fill is in the Trade Book.",
        400,
    )


def test_an_order_the_sandbox_does_not_have_is_said_in_words_with_its_404(manager):
    # It said "Order 2612219999 not found".
    assert manager.cancel_order("2612219999") == _refused(
        "The sandbox has no such order, so nothing was cancelled. An order placed in Live mode "
        "can be cancelled only in Live mode.",
        404,
    )
    assert manager.modify_order("2612219999", {"quantity": 20}) == _refused(
        "The sandbox has no such order, so nothing was changed. An order placed in Live mode can "
        "be changed only in Live mode.",
        404,
    )


def test_a_price_the_order_does_not_have_is_named_as_the_trader_names_it(manager):
    resting = _place(manager)
    # It said "LIMIT orders do not accept a trigger_price", the request's field name.
    assert manager.modify_order(resting, {"trigger_price": 785}) == _refused(
        "A limit order has no trigger price to change, so nothing was changed. Change its limit "
        "price instead.",
        400,
    )
    assert _status(resting) == "open"


def test_a_delivery_sale_of_too_few_shares_says_what_is_left_and_what_to_do(manager):
    # v0.26.0. It said "Cannot sell SBIN in CNC. No positions or holdings available. CNC (delivery)
    # requires existing shares. Use MIS for intraday short selling.", then "Cannot sell 20 shares of
    # SBIN in CNC. Only 10 shares available (Position: 0, Holdings: 10)".
    from database.sandbox_db import SandboxHoldings, SandboxOrders, db_session

    def sell(quantity):
        ok, answer, code = manager.place_order(
            {
                "symbol": "SBIN",
                "exchange": "NSE",
                "action": "SELL",
                "quantity": quantity,
                "price": 0,
                "trigger_price": 0,
                "price_type": "MARKET",
                "product": "CNC",
                "strategy": "words",
            }
        )
        assert (ok, code, answer["status"], answer["mode"]) == (False, 400, "error", "analyze")
        order = SandboxOrders.query.filter_by(orderid=answer["orderid"]).first()
        # The Orders page says why from the order's own row: the same sentence.
        assert (order.order_status, order.rejection_reason) == ("rejected", answer["message"])
        return answer["message"]

    assert sell(20) == (
        "You have no SBIN left to sell in Delivery (CNC), so nothing was sold. To sell first and "
        "buy back the same day, choose Intraday (MIS)."
    )
    db_session.add(
        SandboxHoldings(
            user_id=USER,
            symbol="SBIN",
            exchange="NSE",
            quantity=10,
            average_price=Decimal("700.00"),
            settlement_date=datetime.now().date(),
        )
    )
    db_session.commit()
    assert sell(20) == (
        "You have 10 shares of SBIN left to sell in Delivery (CNC), not 20, so nothing was sold. "
        "Sell 10 or fewer."
    )


def test_a_place_the_sandbox_broke_on_is_not_confirmed_and_names_no_exception(manager, monkeypatch):
    import sandbox.order_manager as order_manager

    def broken(symbol, exchange):
        raise RuntimeError("boom: (sqlite3.OperationalError) database is locked")

    monkeypatch.setattr(order_manager, "get_symbol_info", broken)
    order = {"symbol": "SBIN", "exchange": "NSE", "action": "BUY", "quantity": 1,
             "price": 790.0, "trigger_price": 0, "price_type": "LIMIT", "product": "CNC"}  # fmt: skip
    # It said "Error placing order: boom: (sqlite3.OperationalError) database is locked".
    assert manager.place_order(order) == _refused(sandbox_words.ORDER_NOT_CONFIRMED, 500)


def test_a_change_or_cancel_the_sandbox_broke_on_is_not_confirmed(manager, monkeypatch):
    import sandbox.order_manager as order_manager

    resting = _place(manager)

    def broken(*args, **kwargs):
        raise RuntimeError("boom: (sqlite3.OperationalError) database is locked")

    monkeypatch.setattr(order_manager, "update", broken)
    # They said "Error modifying order: boom ..." and "Error cancelling order: boom ...".
    assert manager.modify_order(resting, {"quantity": 20}) == _refused(
        sandbox_words.MODIFY_NOT_CONFIRMED, 500
    )
    assert manager.cancel_order(resting) == _refused(sandbox_words.CANCEL_NOT_CONFIRMED, 500)


def _service(monkeypatch, manager_class):
    import services.sandbox_service as sandbox_service

    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: USER)
    monkeypatch.setattr(sandbox_service, "OrderManager", manager_class)
    return sandbox_service


def test_the_service_says_its_own_breaks_as_not_confirmed(manager, monkeypatch):
    class Broken:
        def __init__(self, user_id):
            raise RuntimeError("boom: (sqlite3.OperationalError) unable to open database file")

    service = _service(monkeypatch, Broken)
    order = {"symbol": "SBIN", "exchange": "NSE", "action": "BUY", "quantity": 1,
             "pricetype": "MARKET", "product": "CNC", "orderid": "2612210001"}  # fmt: skip
    # They said "Sandbox order placement error: boom ...", "... modification error: ..." and so on.
    assert service.sandbox_place_order(order, "key", order) == _refused(
        sandbox_words.ORDER_NOT_CONFIRMED, 500
    )
    assert service.sandbox_modify_order(order, "key", order) == _refused(
        sandbox_words.MODIFY_NOT_CONFIRMED, 500
    )
    assert service.sandbox_cancel_order(order, "key", order) == _refused(
        sandbox_words.CANCEL_NOT_CONFIRMED, 500
    )
    assert service.sandbox_cancel_all_orders({}, "key", {}) == _refused(
        sandbox_words.CANCEL_ALL_NOT_CONFIRMED, 500
    )


def test_cancel_all_counts_in_words_and_keeps_its_lists(manager, monkeypatch):
    from sandbox.order_manager import OrderManager

    service = _service(monkeypatch, OrderManager)
    first, second = _place(manager), _place(manager, price=780.0)
    ok, answer, code = service.sandbox_cancel_all_orders({}, "key", {})
    # It said "Canceled 2 orders. Failed to cancel 0 orders.".
    assert (ok, code) == (True, 200)
    assert sorted(answer.pop("canceled_orders")) == sorted([first, second])
    assert answer == {
        "status": "success",
        "message": "2 orders cancelled.",
        "failed_cancellations": [],
        "mode": "analyze",
    }


def test_cancel_all_says_how_many_could_not_be_cancelled(manager, monkeypatch):
    from sandbox.order_manager import OrderManager

    class OneRefused(OrderManager):
        def cancel_order(self, orderid):
            if orderid == refused:
                return _refused(sandbox_words.ended("cancelled", "complete"), 400)
            return super().cancel_order(orderid)

    service = _service(monkeypatch, OneRefused)
    kept, refused = _place(manager), _place(manager, price=780.0)
    ok, answer, code = service.sandbox_cancel_all_orders({}, "key", {})
    assert (ok, code) == (True, 200)
    assert answer["message"] == "1 order cancelled; 1 could not be cancelled. Check Orders for it."
    assert answer["canceled_orders"] == [kept]
    assert answer["failed_cancellations"] == [
        {"orderid": refused, "message": sandbox_words.ended("cancelled", "complete")}
    ]


def test_the_words_name_no_code_and_count_as_a_trader_counts():
    said = [
        sandbox_words.ORDER_NOT_CONFIRMED,
        sandbox_words.MODIFY_NOT_CONFIRMED,
        sandbox_words.CANCEL_NOT_CONFIRMED,
        sandbox_words.CANCEL_ALL_NOT_CONFIRMED,
        sandbox_words.no_such_order("changed"),
        sandbox_words.no_such_order("cancelled"),
    ]
    for verb in ("changed", "cancelled"):
        said += [sandbox_words.ended(verb, s) for s in ("complete", "cancelled", "rejected", "x")]
    for kind in ("MARKET", "LIMIT", "SL", "SL-M"):
        said += [sandbox_words.no_price_to_change(kind, f) for f in ("price", "trigger_price")]
    said += [sandbox_words.cancel_all(c, f) for c in (0, 1, 3) for f in (0, 1, 2)]
    said += [sandbox_words.DAY_ORDER_ENDED, sandbox_words.day_order_ended_overnight("03:00")]
    said += [sandbox_words.too_few_shares("SBIN", 20, left) for left in (-5, 0, 1, 10)]
    for sentence in said:
        assert sentence.endswith("."), sentence
        for word in DEVELOPER_WORDS:
            assert word not in sentence, (word, sentence)
    assert sandbox_words.ended("changed", "x") == (
        "This order is no longer working, so nothing was changed. Check its status in Orders."
    )
    assert sandbox_words.no_price_to_change("SL-M", "price") == (
        "A stop-loss market order has no limit price to change, so nothing was changed. Change "
        "its trigger price instead."
    )
    assert sandbox_words.no_price_to_change("MARKET", "trigger_price") == (
        "A market order has no trigger price to change, so nothing was changed."
    )
    assert [sandbox_words.cancel_all(*n) for n in ((1, 0), (3, 0), (0, 2), (2, 2))] == [
        "1 order cancelled.",
        "3 orders cancelled.",
        "No order was cancelled: 2 could not be. Check Orders for them.",
        "2 orders cancelled; 2 could not be cancelled. Check Orders for them.",
    ]
