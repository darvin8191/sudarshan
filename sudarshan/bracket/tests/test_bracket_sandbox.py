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
