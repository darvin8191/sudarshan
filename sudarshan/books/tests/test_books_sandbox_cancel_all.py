"""Cancel all in Analyze mode cancels every order the sandbox can still cancel (v0.25.0).

A stop waiting for its trigger is "trigger pending" in the sandbox (sandbox/order_manager.py writes
it with a space). Cancel all (services/sandbox_service.py) kept the orders whose status was "open",
"pending" or "trigger_pending", so such a stop stayed working, and with nothing else working
Cancel all answered that there was nothing to cancel. It now takes the order manager's own
statuses (``_PENDING_STATUSES``, the set its cancel, its change and the engine's fill each claim
an order on), so there is one list, not two.

Every Cancel all in Analyze mode comes here: the Orders page's, the API's (TradingView, Python, the
agent, Flow's node), the scalping terminal's F7 and the kill switch's sandbox step.

The real sandbox tables, OrderManager and service run on a throwaway database (this folder's
conftest) with a seeded symbol master and a fixed quote; no test opens a connection.
"""

from __future__ import annotations

import os
import warnings
from datetime import datetime
from decimal import Decimal

import pytest

USER = "books-sandbox-cancel-all-owner"
SYMBOLS = [
    {"symbol": "SBIN", "brsymbol": "SBIN-EQ", "name": "STATE BANK OF INDIA", "exchange": "NSE",
     "brexchange": "NSE", "token": "3045", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05, "contract_value": 1.0},
]  # fmt: skip
CAPITAL = Decimal("10000000.00")
_prepared = False


def _green_socket():
    """eventlet's green socket class, which patching the plain socket does not cover; None when
    eventlet is not installed (it is only in the production server's packages)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # eventlet warns that it is deprecated
            from eventlet.greenio.base import GreenSocket
    except ImportError:
        return None
    return GreenSocket


def _refuse_outside(address) -> None:
    host = address[0] if isinstance(address, tuple) else None
    if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
        raise ConnectionRefusedError(f"this test may not reach {host}")


@pytest.fixture(autouse=True)
def _no_outside_connection(monkeypatch):
    """Nothing here may reach another host: every proxy setting is dropped (the session's proxy
    listens on this machine and forwards anywhere), and a connect to anything but this machine is
    refused before it is made, from a plain socket or from eventlet's green one."""
    import socket

    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    sockets = [socket.socket]
    green = _green_socket()
    if green is not None:
        sockets.append(green)
    for kind in sockets:
        real_connect, real_connect_ex = kind.connect, kind.connect_ex

        def connect(self, address, _real=real_connect):
            _refuse_outside(address)
            return _real(self, address)

        def connect_ex(self, address, _real=real_connect_ex):
            _refuse_outside(address)
            return _real(self, address)

        monkeypatch.setattr(kind, "connect", connect)
        monkeypatch.setattr(kind, "connect_ex", connect_ex)


def test_the_guard_refuses_an_outside_host():
    import socket

    assert not [n for n in os.environ if n.lower().endswith("_proxy")]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as outside:
        with pytest.raises(ConnectionRefusedError):
            outside.connect(("1.1.1.1", 443))
        with pytest.raises(ConnectionRefusedError):
            outside.connect_ex(("1.1.1.1", 443))
    kind = _green_socket()
    if kind is None:
        return
    green = kind(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(ConnectionRefusedError):
            green.connect(("1.1.1.1", 443))
    finally:
        green.close()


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
    db_session.add(
        SandboxFunds(
            user_id=USER,
            total_capital=CAPITAL,
            available_balance=CAPITAL,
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
def service(monkeypatch):
    """The sandbox service for the owner's key, the market at 800: a buy limit at 790 rests, and
    a buy stop triggered at 820 waits for its trigger."""
    _prepare()
    _reset()
    import services.sandbox_service as sandbox_service
    from sandbox.execution_engine import ExecutionEngine

    monkeypatch.delenv("SUDARSHAN_RISK_GUARD", raising=False)
    quote = {"ltp": 800.0, "bid": 800.0, "ask": 800.0, "high": 880.0, "low": 720.0}
    monkeypatch.setattr(ExecutionEngine, "_fetch_quote", lambda self, symbol, exchange: quote)
    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: USER)
    yield sandbox_service
    from database.sandbox_db import db_session

    db_session.remove()


def _place(price_type: str, price: float = 0, trigger: float = 0) -> str:
    from sandbox.order_manager import OrderManager

    order = {
        "symbol": "SBIN",
        "exchange": "NSE",
        "action": "BUY",
        "quantity": 10,
        "price": price,
        "trigger_price": trigger,
        "price_type": price_type,
        "product": "CNC",
        "strategy": "cancel all",
    }
    ok, answer, code = OrderManager(USER).place_order(order)
    assert (ok, code) == (True, 200), answer
    return answer["orderid"]


def _orders() -> dict[str, tuple[str, object]]:
    """Every order of the owner: its status and when it last changed."""
    from database.sandbox_db import SandboxOrders, db_session

    db_session.remove()
    rows = SandboxOrders.query.filter_by(user_id=USER).all()
    return {row.orderid: (row.order_status, row.update_timestamp) for row in rows}


def _available() -> Decimal:
    from database.sandbox_db import SandboxFunds, db_session

    db_session.remove()
    return SandboxFunds.query.filter_by(user_id=USER).first().available_balance


def test_the_defect_a_stop_waiting_for_its_trigger_is_cancelled(service):
    stop = _place("SL-M", trigger=820.0)
    assert _orders()[stop][0] == "trigger pending"
    assert _available() < CAPITAL  # the stop's margin is blocked

    ok, answer, code = service.sandbox_cancel_all_orders({}, "key", {})

    # It answered "No open orders to cancel" and the stop stayed "trigger pending".
    assert (ok, code) == (True, 200)
    assert answer == {
        "status": "success",
        "message": "1 order cancelled.",
        "canceled_orders": [stop],
        "failed_cancellations": [],
        "mode": "analyze",
    }
    assert _orders()[stop][0] == "cancelled"
    assert _available() == CAPITAL  # and its margin is released


def test_a_filled_or_cancelled_order_is_left_alone_and_the_counts_are_right(service):
    filled = _place("MARKET")
    gone = _place("LIMIT", price=790.0)
    ok, _answer, _code = service.sandbox_cancel_order({"orderid": gone}, "key", {})
    assert ok
    resting = _place("LIMIT", price=780.0)
    stop = _place("SL", price=832.0, trigger=830.0)
    before = _orders()
    assert {orderid: status for orderid, (status, _at) in before.items()} == {
        filled: "complete",
        gone: "cancelled",
        resting: "open",
        stop: "trigger pending",
    }

    ok, answer, code = service.sandbox_cancel_all_orders({}, "key", {})

    assert (ok, code) == (True, 200)
    assert sorted(answer.pop("canceled_orders")) == sorted([resting, stop])
    assert answer == {
        "status": "success",
        "message": "2 orders cancelled.",
        "failed_cancellations": [],
        "mode": "analyze",
    }
    after = _orders()
    # The filled and the cancelled order are untouched, to the timestamp.
    assert after[filled] == before[filled]
    assert after[gone] == before[gone]
    assert after[resting][0] == after[stop][0] == "cancelled"


def test_with_nothing_working_it_says_so_and_changes_nothing(service):
    filled = _place("MARKET")
    gone = _place("SL-M", trigger=820.0)
    assert service.sandbox_cancel_order({"orderid": gone}, "key", {})[0]
    before = _orders()

    ok, answer, code = service.sandbox_cancel_all_orders({}, "key", {})

    # The toast's sentence (frontend books/sandboxToast.ts `cancelAllToast`), and the lists every
    # reader counts (the Orders page, Telegram, the kill switch) empty, as before.
    assert (ok, code) == (True, 200)
    assert answer == {
        "status": "success",
        "message": "No working orders to cancel.",
        "canceled_orders": [],
        "failed_cancellations": [],
        "mode": "analyze",
    }
    assert _orders() == before
    assert before[filled][0] == "complete"


def test_cancel_all_takes_the_order_managers_own_statuses():
    """One list: the statuses Cancel all takes are the ones the order manager cancels from."""
    import services.sandbox_service as sandbox_service
    from sandbox import order_manager

    assert sandbox_service._PENDING_STATUSES is order_manager._PENDING_STATUSES
    assert set(order_manager._PENDING_STATUSES) == {"open", "trigger pending"}
