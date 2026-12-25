"""The server watch's sandbox exit through the real sandbox (M5.20, M5): its tables, its order
manager and its position lock on a throwaway database, a seeded symbol and a fixed quote. The owner
tries the sandbox first, so the whole way from the exit request to a flat position is run here; the
other sandbox tests (test_bracket_sender.py) fake its answers. No connection leaves this machine.
"""

# ruff: noqa: F811 - the fixtures are imported

from __future__ import annotations

import threading
from decimal import Decimal

import pytest

import restx_api  # noqa: F401 - imported first, as the app does, to settle its import cycle
from sudarshan.books.tests.test_books_sandbox_day import (
    USER,
    _no_outside_connection,  # noqa: F401 - the guard
    sandbox,  # noqa: F401 - the real sandbox on a throwaway database
)
from sudarshan.bracket import contract as c
from sudarshan.bracket import flag, sender

ASK = {"book": c.SANDBOX, "exchange": "NSE", "symbol": "SBIN", "product": "CNC", "side": c.LONG}


@pytest.fixture
def owner(sandbox, monkeypatch):
    """The owner logged in, the stage at sandbox, and Semi-Auto on: it must not matter."""
    import services.sandbox_service as sandbox_service
    from services import order_router_service as router

    class Owner:
        name, api_key, broker, token = "owner", "KEY", "upstox", "token"

        def fresh(self):
            return True

    monkeypatch.setenv(flag.ENV, "sandbox")
    monkeypatch.setattr(sender, "Owner", Owner)
    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: USER)
    monkeypatch.setattr(router, "order_mode_for_api_key", lambda key: router.OrderMode.SEMI_AUTO)
    monkeypatch.setattr(sender, "instrument", lambda *_: {"key": "NSE_EQ|x", "lot": 1,
                                                          "tick": 0.05, "session": {}})  # fmt: skip
    return sandbox


def hold(quantity: int, symbol: str = "SBIN", product: str = "CNC") -> None:
    from database.sandbox_db import SandboxPositions, db_session

    db_session.add(SandboxPositions(
        user_id=USER, symbol=symbol, exchange="NSE", product=product, quantity=quantity,
        average_price=Decimal("790"), ltp=Decimal("800"), margin_blocked=Decimal("7900"),
    ))  # fmt: skip
    db_session.commit()
    db_session.remove()


def held(symbol: str = "SBIN") -> int:
    from database.sandbox_db import SandboxPositions, db_session

    db_session.remove()
    rows = SandboxPositions.query.filter_by(user_id=USER, symbol=symbol).all()
    return sum(int(row.quantity) for row in rows)


def orders() -> list:
    from database.sandbox_db import SandboxOrders, db_session

    db_session.remove()
    rows = SandboxOrders.query.filter_by(user_id=USER).all()
    return [(row.action, int(row.quantity), row.order_status) for row in rows]


def look() -> dict:
    return sender.look(c.SANDBOX, [ASK], 0)["positions"][0]


@pytest.mark.parametrize(
    ("quantity", "side", "action"), [(10, c.LONG, "SELL"), (-10, c.SHORT, "BUY")]
)
def test_m5_the_real_sandbox_closes_the_whole_position_with_one_order(
    owner, quantity, side, action
):
    hold(quantity, product="MIS" if quantity < 0 else "CNC")
    ask = {**ASK, "side": side, "product": "MIS" if quantity < 0 else "CNC"}
    answer = sender.exit_position(ask, 10, 1, 800.0)
    assert (answer["outcome"], answer["quantity"]) == (c.SENT, 10), answer
    assert held() == 0 and orders() == [(action, 10, "complete")]
    assert sender.exit_position(ask, 10, 1, 800.0)["outcome"] == c.FLAT
    assert len(orders()) == 1


def test_l6_the_sandboxs_order_row_names_the_server_watch(owner):
    """Who closed a position is read from this name (the journal, the alerts, and the cancel of an
    order left behind, sudarshan/books): an exit under another name is a strategy's there."""
    from database.sandbox_db import SandboxOrders, SandboxTrades, db_session

    hold(10)
    assert sender.exit_position(ASK, 10, 1, 800.0)["outcome"] == c.SENT
    db_session.remove()
    row = SandboxOrders.query.filter_by(user_id=USER).one()
    assert (row.strategy, row.price_type, row.product) == ("Server watch", "MARKET", "CNC")
    assert SandboxTrades.query.filter_by(orderid=row.orderid).one().strategy == "Server watch"


def test_m5_the_real_sandboxs_rows_say_what_is_held(owner):
    hold(10)
    facts = look()
    assert (facts["held"], facts["average"], facts["price"], facts["busy"]) == (
        10,
        790.0,
        800.0,
        None,
    )
    sender.exit_position(ASK, 10, 1, 800.0)
    assert look()["held"] == 0


def test_r2_many_exits_at_once_close_the_sandbox_position_once(owner):
    hold(10)
    start, answers = threading.Barrier(6), []

    def run():
        from database.sandbox_db import db_session

        start.wait(10)
        try:
            answers.append(sender.exit_position(ASK, 10, 1, 800.0)["outcome"])
        finally:
            db_session.remove()

    threads = [threading.Thread(target=run, daemon=True) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert held() == 0 and len(orders()) == 1, (answers, orders())
    assert answers.count(c.SENT) == 1 and set(answers) <= {c.SENT, c.BUSY, c.FLAT}


def rest(action: str, quantity: int, strategy: str = "Positions", order_id: str = "SB-OWN-1",
         product: str = "CNC"):  # fmt: skip
    """A stop of the owner's own resting in the sandbox, as its order ticket leaves one."""
    from database.sandbox_db import SandboxOrders, db_session

    db_session.add(SandboxOrders(
        orderid=order_id, user_id=USER, strategy=strategy, symbol="SBIN", exchange="NSE",
        action=action, quantity=quantity, price=None, trigger_price=Decimal("760"),
        price_type="SL-M", product=product, order_status="trigger pending", filled_quantity=0,
        pending_quantity=quantity, margin_blocked=Decimal("0"),
    ))  # fmt: skip
    db_session.commit()
    db_session.remove()


def test_l15_the_real_sandbox_cancels_his_own_stop_before_its_exit(owner):
    """The owner's Analyze check: his own sandbox stop is cancelled, then the position closed."""
    hold(10)
    rest("SELL", 10)
    answer = sender.exit_position(ASK, 10, 1, 800.0)
    assert answer["outcome"] == c.SENT, answer
    assert answer["cancelled"] == "Your SELL stop for 10 (trigger ₹760.00)"
    assert held() == 0
    assert sorted(orders()) == [("SELL", 10, "cancelled"), ("SELL", 10, "complete")]
    assert look()["exit_filled"] is None
    assert (
        sender.look(c.SANDBOX, [{**ASK, "exit_orders": answer["order_ids"]}], 0)["positions"][0][
            "exit_filled"
        ]
        == 10
    )


def test_l20_the_real_sandbox_leaves_a_strategys_stop_alone(owner):
    hold(10)
    rest("SELL", 10, strategy="My strategy")
    answer = sender.exit_position(ASK, 10, 1, 800.0)
    assert answer["outcome"] == c.SENT and answer["cancelled"] == ""
    assert ("SELL", 10, "trigger pending") in orders()


def test_l16_a_sandbox_stop_that_cannot_be_cancelled_holds_the_exit(owner, monkeypatch):
    import services.sandbox_service as sandbox_service

    hold(10)
    rest("SELL", 10)
    monkeypatch.setattr(sandbox_service, "sandbox_cancel_order",
                        lambda *_: (False, {"status": "error"}, 400))  # fmt: skip
    answer = sender.exit_position(ASK, 10, 1, 800.0)
    assert answer["outcome"] == c.OWN_RESTS and answer["asked"] is False
    assert answer["message"] == "Your SELL stop for 10 (trigger ₹760.00)"
    assert held() == 10 and orders() == [("SELL", 10, "trigger pending")]


def test_l21_the_sandbox_cancels_nothing_of_his_when_another_order_is_already_the_exit(owner):
    """His own sandbox stop rests beside a strategy's limit that the price has reached (L7): that
    limit is the exit and the server sends nothing, so his stop stays. Before, it was cancelled
    first and the answer then said the other order was closing the position."""
    from database.sandbox_db import SandboxOrders, db_session

    hold(10)
    rest("SELL", 10)
    db_session.add(SandboxOrders(
        orderid="SB-THEIRS-1", user_id=USER, strategy="My strategy", symbol="SBIN",
        exchange="NSE", action="SELL", quantity=10, price=Decimal("795"), trigger_price=None,
        price_type="LIMIT", product="CNC", order_status="open", filled_quantity=0,
        pending_quantity=10, margin_blocked=Decimal("0"),
    ))  # fmt: skip
    db_session.commit()
    db_session.remove()
    answer = sender.exit_position(ASK, 10, 1, 800.0)
    assert answer["outcome"] == c.OWN_ORDER and answer["cancelled"] == "", answer
    assert held() == 10
    assert sorted(orders()) == [("SELL", 10, "open"), ("SELL", 10, "trigger pending")]
