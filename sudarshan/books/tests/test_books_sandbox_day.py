"""The sandbox ends its day orders when their session closes, as Upstox does (v0.25.0).

The sandbox cancelled only its MIS orders, at the square-off, and kept every other order working
overnight and on later days: a NRML stop on an option stayed working past the close (14 Dec). Its
order book shows the current session's orders only and Cancel all cancels from that book, so an
order from an earlier session went on working where the trader could neither see nor cancel it.

Now every working order ends at the close of its exchange on the day it was placed (an expiring
NFO or BFO contract at its stop when that comes first), or at the next session boundary when it
was placed after that close or on a day its exchange does not trade: status cancelled, the reason
in its ``rejection_reason`` and its update, the margin it blocked released, nothing charged. And
the margin reconciliation counts what working orders hold: it released it after every fill, so
the order's end was then refused and left it working (sudarshan/books/sandbox_day.py).

Review 2 (L2): an order the session boundary ends (placed after its close, or on a day its
exchange does not trade) said "Ended at the close", naming a close it never saw. It says it was
placed while the market was closed, and to place it again when the market opens.

The real sandbox tables, order manager, square-off sweep, catch-ups and market calendar run on a
throwaway database (this folder's conftest) with a seeded symbol master and a fixed quote. The
sweep runs at a frozen instant; no test opens a connection.
"""

from __future__ import annotations

import itertools
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

USER = "books-sandbox-day-owner"
OTHER = "books-sandbox-day-member"
IST = ZoneInfo("Asia/Kolkata")
CAPITAL = Decimal("10000000.00")
REASON = "Ended at the close: a day order does not carry to the next session."
#: The reason of an order the 03:00 session boundary ends (review 2, L2).
OVERNIGHT = (
    "Ended at 03:00: it was placed while the market was closed, and the sandbox does not keep "
    "an order for the next session. Place it again when the market opens."
)
#: Either: a test on the real clock cannot know which ends an order placed just now.
ENDED = (REASON, OVERNIGHT)
SYMBOLS = [
    {"symbol": "SBIN", "brsymbol": "SBIN-EQ", "name": "STATE BANK OF INDIA", "exchange": "NSE",
     "brexchange": "NSE", "token": "3045", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05, "contract_value": 1.0},
    {"symbol": "INFY", "brsymbol": "INFY-EQ", "name": "INFOSYS", "exchange": "NSE",
     "brexchange": "NSE", "token": "1594", "lotsize": 1, "instrumenttype": "EQ",
     "tick_size": 0.05, "contract_value": 1.0},
]  # fmt: skip
_prepared = False
_ids = itertools.count(1)


def _refuse_outside(address) -> None:
    host = address[0] if isinstance(address, tuple) else None
    if host is not None and host not in ("127.0.0.1", "::1", "localhost"):
        raise ConnectionRefusedError(f"this test may not reach {host}")


@pytest.fixture(autouse=True)
def _no_outside_connection(monkeypatch):
    """Nothing here may reach another host: every proxy setting is dropped (the session's proxy
    listens on this machine and forwards anywhere), and a connect to anything but this machine is
    refused before it is made. The process is not monkey-patched (asserted), so no green socket
    could pass this guard, and no instance is started here."""
    import socket

    from utils.runtime import is_monkey_patched

    assert not is_monkey_patched("socket"), "a green socket would pass this guard"
    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def connect(self, address):
        _refuse_outside(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        _refuse_outside(address)
        return real_connect_ex(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


def test_the_guard_refuses_an_outside_host():
    import socket

    assert not [n for n in os.environ if n.lower().endswith("_proxy")]
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as outside:
        with pytest.raises(ConnectionRefusedError):
            outside.connect(("1.1.1.1", 443))
        with pytest.raises(ConnectionRefusedError):
            outside.connect_ex(("1.1.1.1", 443))


def _prepare() -> None:
    global _prepared
    if _prepared:
        return
    from database.market_calendar_db import init_db as init_calendar
    from database.sandbox_db import init_db as init_sandbox
    from database.symbol import init_db as init_symbols

    init_symbols()
    init_sandbox()
    init_calendar()
    _prepared = True


@contextmanager
def _listed():
    """The symbol master with the two shares, for one test. Left there, every other contract was
    unknown to the tests after these, which take an empty master for "not downloaded"."""
    from database.symbol import SymToken
    from database.symbol import db_session as symbols

    added = []
    for spec in SYMBOLS:
        where = {name: spec[name] for name in ("symbol", "exchange")}
        if SymToken.query.filter_by(**where).first() is None:
            symbols.add(SymToken(**spec))
            added.append(where)
    symbols.commit()
    symbols.remove()
    try:
        yield
    finally:
        symbols.remove()
        for where in added:
            SymToken.query.filter_by(**where).delete()
        symbols.commit()
        symbols.remove()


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

    for user in (USER, OTHER):
        for model in (SandboxOrders, SandboxTrades, SandboxPositions, SandboxHoldings, SandboxGTT):
            model.query.filter_by(user_id=user).delete()
        SandboxFunds.query.filter_by(user_id=user).delete()
        db_session.add(
            SandboxFunds(
                user_id=user,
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


def test_the_symbol_master_is_left_as_it_was():
    """A row another test listed stays, too."""
    from database.symbol import SymToken, db_session

    _prepare()

    def listed() -> list[str]:
        db_session.remove()
        return sorted(row.symbol for row in SymToken.query.all())

    was = listed()
    assert "SBIN" not in was
    with _listed():
        with _listed():
            assert listed() == sorted([*was, "INFY", "SBIN"])
        assert listed() == sorted([*was, "INFY", "SBIN"])
    assert listed() == was
    db_session.remove()


@pytest.fixture
def sandbox(monkeypatch):
    """The sandbox on a throwaway database, the market at 800 for every symbol, every event the
    sandbox publishes recorded (``sandbox.events``) instead of sent."""
    _prepare()
    _reset()
    from sandbox.execution_engine import ExecutionEngine
    from utils.event_bus import bus

    monkeypatch.delenv("SUDARSHAN_RISK_GUARD", raising=False)
    monkeypatch.setenv("SESSION_EXPIRY_TIME", "03:00")
    quote = {"ltp": 800.0, "bid": 800.0, "ask": 800.0, "high": 880.0, "low": 720.0}
    monkeypatch.setattr(ExecutionEngine, "_fetch_quote", lambda self, symbol, exchange: quote)
    monkeypatch.setattr(
        ExecutionEngine, "_fetch_quotes_batch", lambda self, symbols: dict.fromkeys(symbols, quote)
    )
    events: list = []
    monkeypatch.setattr(bus, "publish", events.append)

    class Sandbox:
        pass

    found = Sandbox()
    found.events = events
    from database.sandbox_db import db_session

    with _listed():
        yield found
    db_session.remove()


def at(text: str) -> datetime:
    """An instant in IST, "2026-12-14 15:30" or with seconds."""
    return datetime.fromisoformat(text).replace(tzinfo=IST)


def _sweep(monkeypatch, when: datetime) -> None:
    """The square-off scheduler's sweep (its one-minute job) at ``when``."""
    import sandbox.squareoff_manager as squareoff

    real = squareoff.datetime

    class Frozen(real):
        @classmethod
        def now(cls, tz=None):
            return when.astimezone(tz) if tz is not None else when.replace(tzinfo=None)

    monkeypatch.setattr(squareoff, "datetime", Frozen)
    try:
        squareoff.SquareOffManager().check_and_square_off()
    finally:
        monkeypatch.setattr(squareoff, "datetime", real)


@pytest.fixture
def only_the_day_end(monkeypatch):
    """The sweep's expiry steps decide by the real clock; leave them out where a test's frozen
    instant must decide alone (as test/test_gthread_sandbox_squareoff.py does)."""
    from sandbox import position_manager
    from sandbox.squareoff_manager import SquareOffManager

    monkeypatch.setattr(position_manager, "cleanup_expired_contracts", lambda: None)
    monkeypatch.setattr(SquareOffManager, "_cancel_expired_contract_orders", lambda self: 0)


def _seed(
    symbol: str,
    exchange: str,
    placed: datetime,
    *,
    product: str = "NRML",
    price_type: str = "LIMIT",
    status: str | None = None,
    margin: str | None = None,
    user: str = USER,
    quantity: int = 65,
) -> str:
    """A working order placed at ``placed``, its margin blocked as placing it would have."""
    from sqlalchemy import null

    from database.sandbox_db import SandboxOrders, db_session
    from sandbox.fund_manager import FundManager

    orderid = f"2612{next(_ids):010d}"
    if margin:
        assert FundManager(user).block_margin(Decimal(margin), f"order {orderid}")[0]
    stop = price_type in ("SL", "SL-M")
    db_session.add(
        SandboxOrders(
            orderid=orderid,
            user_id=user,
            strategy="",
            symbol=symbol,
            exchange=exchange,
            action="SELL" if stop else "BUY",
            quantity=quantity,
            price=None if price_type == "SL-M" else Decimal("100.00"),
            trigger_price=Decimal("101.00") if stop else None,
            price_type=price_type,
            product=product,
            order_status=status or ("trigger pending" if stop else "open"),
            filled_quantity=0,
            pending_quantity=quantity,
            margin_blocked=Decimal(margin) if margin else null(),
            order_timestamp=placed.replace(tzinfo=None),
        )
    )
    db_session.commit()
    db_session.remove()
    return orderid


def _order(orderid: str):
    from database.sandbox_db import SandboxOrders, db_session

    db_session.remove()
    row = SandboxOrders.query.filter_by(orderid=orderid).first()
    found = (row.order_status, row.rejection_reason, row.update_timestamp)
    db_session.remove()
    return found


def _funds(user: str = USER) -> dict[str, Decimal]:
    from database.sandbox_db import SandboxFunds, db_session

    db_session.remove()
    row = SandboxFunds.query.filter_by(user_id=user).first()
    found = {
        "available": row.available_balance,
        "used": row.used_margin,
        "realized": row.realized_pnl,
        "charges": row.total_charges or Decimal("0"),
        "today_charges": row.today_charges or Decimal("0"),
    }
    db_session.remove()
    return found


def _working(user: str = USER) -> list[str]:
    from database.sandbox_db import SandboxOrders, db_session

    db_session.remove()
    rows = SandboxOrders.query.filter(
        SandboxOrders.user_id == user,
        SandboxOrders.order_status.in_(("open", "trigger pending")),
    ).all()
    found = sorted(row.orderid for row in rows)
    db_session.remove()
    return found


# -- When an order's day ends, per exchange and day ------------------------------------------

#: (what, symbol, exchange, placed, still working at, ended at, why): the calendar's closes on
#: Mon 14 Dec 2026 (F&O to 15:45 from 7 Dec), an index contract's 15:30 stop on its expiry day
#: (NIFTY, Tue 15 Dec) and a stock contract's 15:45 one (Tue 29 Dec), a holiday with MCX's evening
#: session (Tue 24 Nov), the Muhurat session (Sun 8 Nov), Christmas, a weekend, and an order
#: placed after its exchange's close, which ends at the 03:00 session boundary. Each one the
#: boundary ends says it was placed while the market was closed (review 2, L2: it said "Ended at
#: the close" too).
CLOSES = [
    ("cash, at 15:30", "SBIN", "NSE", "2026-12-14 10:00", "2026-12-14 15:29:59",
     "2026-12-14 15:30", REASON),
    ("F&O, at 15:45 from 7 Dec 2026", "NIFTY29DEC2625900CE", "NFO", "2026-12-14 10:00",
     "2026-12-14 15:44:59", "2026-12-14 15:45", REASON),
    ("an index contract on its expiry day, at 15:30", "NIFTY15DEC2625900CE", "NFO",
     "2026-12-15 10:00", "2026-12-15 15:29:59", "2026-12-15 15:30", REASON),
    ("a stock contract on its expiry day, at 15:45", "RELIANCE29DEC261600CE", "NFO",
     "2026-12-29 10:00", "2026-12-29 15:44:59", "2026-12-29 15:45", REASON),
    ("a BSE index contract on its expiry day, at 15:30", "SENSEX17DEC2685000CE", "BFO",
     "2026-12-17 10:00", "2026-12-17 15:29:59", "2026-12-17 15:30", REASON),
    ("currency, at 17:00", "USDINR29DEC26FUT", "CDS", "2026-12-14 10:00", "2026-12-14 16:59:59",
     "2026-12-14 17:00", REASON),
    ("MCX, at 23:55", "CRUDEOIL18JAN27FUT", "MCX", "2026-12-14 10:00", "2026-12-14 23:54:59",
     "2026-12-14 23:55", REASON),
    ("MCX's evening session on a holiday, at 23:55", "CRUDEOIL18JAN27FUT", "MCX",
     "2026-11-24 10:00", "2026-11-24 23:54:59", "2026-11-24 23:55", REASON),
    ("cash on that holiday, at the next boundary", "SBIN", "NSE", "2026-11-24 10:00",
     "2026-11-25 02:59:59", "2026-11-25 03:00", OVERNIGHT),
    ("the Muhurat session, at its 15:30 close", "SBIN", "NSE", "2026-11-08 14:30",
     "2026-11-08 15:29:59", "2026-11-08 15:30", REASON),
    ("Christmas, at the next boundary", "SBIN", "NSE", "2026-12-25 10:00", "2026-12-26 02:59:59",
     "2026-12-26 03:00", OVERNIGHT),
    ("a Saturday, at the next boundary", "SBIN", "NSE", "2026-12-19 11:00", "2026-12-20 02:59:59",
     "2026-12-20 03:00", OVERNIGHT),
    ("placed after the close, at the next boundary", "SBIN", "NSE", "2026-12-14 16:00",
     "2026-12-15 02:59:59", "2026-12-15 03:00", OVERNIGHT),
    ("placed after 00:00, at the 03:00 boundary", "SBIN", "NSE", "2026-12-15 01:00",
     "2026-12-15 02:59:59", "2026-12-15 03:00", OVERNIGHT),
    ("MCX placed after its close, at the next boundary", "CRUDEOIL18JAN27FUT", "MCX",
     "2026-12-14 23:58", "2026-12-15 02:59:59", "2026-12-15 03:00", OVERNIGHT),
]  # fmt: skip


@pytest.mark.parametrize(
    "symbol, exchange, placed, working_at, ended_at, why",
    [case[1:] for case in CLOSES],
    ids=[case[0] for case in CLOSES],
)
def test_a_working_order_ends_with_its_session(
    sandbox, monkeypatch, only_the_day_end, symbol, exchange, placed, working_at, ended_at, why
):
    orderid = _seed(symbol, exchange, at(placed), price_type="SL")
    before = _order(orderid)

    _sweep(monkeypatch, at(working_at))
    assert _order(orderid) == before, "ended before its session closed"

    _sweep(monkeypatch, at(ended_at))
    # It stayed "trigger pending" for good.
    status, reason, _when = _order(orderid)
    assert (status, reason) == ("cancelled", why)


def test_an_order_placed_in_the_evening_for_the_next_session_ends_at_0300_saying_why(
    sandbox, monkeypatch, only_the_day_end
):
    """Review 2, L2 (the reviewer's probe): a delivery order placed at 20:00 for the next
    session works until the 03:00 boundary, when the order book stops showing it, and ends there
    with its margin released. It said "Ended at the close: ...", a close it never saw; the order
    book, the order's update and the alert now say it was placed while the market was closed,
    and to place it again when the market opens. An order its close ended keeps its own
    sentence."""
    from events import OrderUpdateEvent

    evening = _seed("SBIN", "NSE", at("2026-12-14 20:00"), product="CNC", margin="7000.00")
    day = _seed("SBIN", "NSE", at("2026-12-14 11:00"), product="CNC", margin="700.00", quantity=1)
    assert _funds()["used"] == Decimal("7700.00")

    _sweep(monkeypatch, at("2026-12-15 02:59"))
    assert _order(evening)[:2] == ("open", None)
    assert _order(day)[:2] == ("cancelled", REASON)

    _sweep(monkeypatch, at("2026-12-15 03:00"))
    assert _order(evening)[:2] == ("cancelled", OVERNIGHT)
    assert _funds()["used"] == 0
    told = [e for e in sandbox.events if isinstance(e, OrderUpdateEvent) and e.orderid == evening]
    assert [(e.order_status, e.rejection_reason) for e in told] == [("cancelled", OVERNIGHT)]


def test_an_expiring_contracts_order_ends_with_the_reason_before_the_expiry_sweep(
    sandbox, monkeypatch
):
    """The sweep's expired-contract step (1b) cancels an order on a contract past its stop, with
    no reason; the day end runs before it, so the trader reads why. (1b decides by the real
    clock, which is past this contract's 15 Dec 2026 stop.)"""
    from sandbox import position_manager

    monkeypatch.setattr(position_manager, "cleanup_expired_contracts", lambda: None)
    stop = _seed("NIFTY15DEC2625900CE", "NFO", at("2026-12-15 10:00"), price_type="SL")
    _sweep(monkeypatch, at("2026-12-15 15:31"))
    assert _order(stop)[:2] == ("cancelled", REASON)


@pytest.mark.parametrize(
    "symbol, exchange, product",
    [("NIFTY29DEC2625900CE", "NFO", "NRML"), ("SBIN", "NSE", "CNC")],
    ids=["NRML", "CNC"],
)
@pytest.mark.parametrize("price_type", ["LIMIT", "SL", "SL-M"])
def test_every_product_and_type_ends(
    sandbox, monkeypatch, only_the_day_end, symbol, exchange, product, price_type
):
    """MIS orders are the square-off's, at its own earlier time (see the start test for one left
    from an earlier session)."""
    orderid = _seed(
        symbol, exchange, at("2026-12-14 10:00"), product=product, price_type=price_type
    )
    _sweep(monkeypatch, at("2026-12-14 15:46"))
    assert _order(orderid)[:2] == ("cancelled", REASON)


def test_a_crypto_order_is_left_working(sandbox, monkeypatch, only_the_day_end):
    """A round-the-clock venue keeps an order until it is cancelled."""
    crypto = _seed("BTCUSD.P", "CRYPTO", at("2026-12-14 10:00"), quantity=1)
    cash = _seed("SBIN", "NSE", at("2026-12-14 10:00"), quantity=10)
    _sweep(monkeypatch, at("2026-12-20 12:00"))
    assert _order(cash)[:2] == ("cancelled", REASON)
    assert _order(crypto)[:2] == ("open", None)


# -- The margin, the charges, the event ---------------------------------------------------------


def test_the_end_releases_exactly_the_orders_block_and_charges_nothing(sandbox, monkeypatch):
    from sandbox.fund_manager import reconcile_margin

    resting = _place("SBIN", "LIMIT", price=700.0)
    _restamp(resting, at("2026-12-14 10:00"))
    # A fill on another share while the order rests: the check after every fill ran.
    _place("INFY", "MARKET", quantity=1)
    during = _funds()
    # The resting order still holds its 7,000 (it held only the position's 800).
    assert during["used"] == Decimal("7800.00")
    assert during["available"] + during["used"] + during["charges"] == CAPITAL

    _sweep(monkeypatch, at("2026-12-14 15:31"))

    # It ends, its 7,000 released once. Before, it stayed working: the check after the fill
    # had released that block, so its end was refused ("only 800.00 is reserved").
    assert _order(resting)[:2] == ("cancelled", REASON)
    after = _funds()
    assert after["used"] == Decimal("800.00")  # the position's, nothing else
    assert after["available"] == during["available"] + Decimal("7000.00")
    assert (after["charges"], after["today_charges"]) == (
        during["charges"],
        during["today_charges"],
    )
    assert after["realized"] == during["realized"]
    assert reconcile_margin(USER, auto_fix=False)[0] is False  # nothing to correct


def test_an_order_an_earlier_check_released_ends_without_a_second_release(sandbox, monkeypatch):
    """An install's state before v0.25.0: the check after a fill released what a working order
    held. Its end must not release it again, nor be refused and leave it working."""
    from sandbox.fund_manager import FundManager, reconcile_margin

    resting = _place("SBIN", "LIMIT", price=700.0)
    _restamp(resting, at("2026-12-14 10:00"))
    assert FundManager(USER).release_margin(Decimal("7000.00"), 0, "the old check")[0]
    assert _funds()["used"] == 0

    _sweep(monkeypatch, at("2026-12-14 15:31"))

    assert _order(resting)[:2] == ("cancelled", REASON)
    funds = _funds()
    assert (funds["used"], funds["available"]) == (Decimal("0.00"), CAPITAL)
    assert reconcile_margin(USER, auto_fix=False)[0] is False


def test_the_open_screens_are_told(sandbox, monkeypatch, only_the_day_end):
    from events import OrderUpdateEvent, SandboxAutoSquareOffEvent

    stop = _seed("SBIN", "NSE", at("2026-12-14 10:00"), price_type="SL-M", quantity=10)
    _sweep(monkeypatch, at("2026-12-14 15:31"))

    told = [e for e in sandbox.events if isinstance(e, OrderUpdateEvent) and e.orderid == stop]
    assert [(e.mode, e.order_status, e.rejection_reason) for e in told] == [
        ("analyze", "cancelled", REASON)
    ]
    swept = [e for e in sandbox.events if isinstance(e, SandboxAutoSquareOffEvent)]
    assert [e.cancelled_orders >= 1 for e in swept] == [True]


def test_a_cancels_update_carries_only_the_reason_it_was_given(sandbox, monkeypatch):
    """Review 2: in ``cancel_order`` the margin release's own message took the reason's name, so
    the cancel of an order that blocked margin went to the open screens with "Margin released:
    ₹7000.00, P&L: ₹0" as its reason (the alert said "Sandbox says: Margin released: ..."), the
    trader's own cancel and the day end's alike. A trader's cancel carries none again, and the
    day end its own sentence (the evening test above); the release and the answer are as
    before."""
    from events import OrderUpdateEvent
    from sandbox.order_manager import OrderManager

    mine = _place("SBIN", "LIMIT", price=700.0)
    assert _funds()["used"] == Decimal("7000.00")
    ok, answer, status = OrderManager(USER).cancel_order(mine)
    assert (ok, status, answer["message"]) == (True, 200, "Order cancelled successfully")
    assert _order(mine)[:2] == ("cancelled", None) and _funds()["used"] == 0
    told = [
        (e.order_status, e.rejection_reason)
        for e in sandbox.events
        if isinstance(e, OrderUpdateEvent) and e.orderid == mine and e.order_status == "cancelled"
    ]
    assert told == [("cancelled", "")]


def test_its_own_reason_reaches_the_book_and_cancel_all_finds_nothing_hidden(sandbox, monkeypatch):
    """The probe's case: a stop from an earlier session stayed TRIGGER PENDING while Cancel all
    answered "No working orders to cancel.", since the book shows this session's orders only."""
    import services.sandbox_service as sandbox_service
    from sandbox.order_manager import OrderManager

    earlier = _seed(
        "SBIN", "NSE", datetime.now(IST) - timedelta(days=3), price_type="SL-M", quantity=10
    )
    today = _place("SBIN", "LIMIT", price=700.0)
    monkeypatch.setattr(sandbox_service, "get_user_id_from_apikey", lambda key: USER)

    # The next session boundary: the end of today's order's day, whenever this runs.
    _sweep(monkeypatch, _next_boundary(datetime.now(IST)))

    assert _working() == []  # nothing left working, seen or unseen
    # Its close or the boundary, as the real clock places them: either says why.
    assert _order(earlier)[0] == "cancelled" and _order(earlier)[1] in ENDED
    ok, book, _ = OrderManager(USER).get_orderbook()
    shown = {row["orderid"]: row for row in book["data"]["orders"]}
    assert shown[today]["order_status"] == "cancelled"
    assert shown[today]["rejection_reason"] in ENDED
    ok, answer, _ = sandbox_service.sandbox_cancel_all_orders({}, "key", {})
    assert answer["message"] == "No working orders to cancel."


# -- Orders left from earlier sessions, at start; nothing else changes ----------------------


def _earlier_world():
    """An account as an install carries it: two orders left working from earlier sessions (one of
    another account), a filled order, a cancelled one, a GTT holding margin, a position."""
    from database.sandbox_db import SandboxGTT, SandboxPositions, db_session
    from sandbox.fund_manager import FundManager

    long_ago = datetime.now(IST) - timedelta(days=4)
    world = {
        "stop": _seed("SBIN", "NSE", long_ago, price_type="SL", margin="650.00", quantity=10),
        "limit": _seed("SBIN", "NSE", long_ago, margin="7000.00", quantity=10),
        # An MIS order the square-off never reached (the app was down at 15:15).
        "mis": _seed("SBIN", "NSE", long_ago, product="MIS", margin="140.00", quantity=1),
        "theirs": _seed("SBIN", "NSE", long_ago, margin="700.00", quantity=1, user=OTHER),
        "filled": _seed("SBIN", "NSE", long_ago, status="complete", quantity=10),
        "cancelled": _seed("SBIN", "NSE", long_ago, status="cancelled", quantity=10),
    }
    assert FundManager(USER).block_margin(Decimal("1500.00"), "GTT")[0]
    db_session.add(
        SandboxGTT(
            gtt_id="GTT-261210-daytest",
            user_id=USER,
            trigger_type="single",
            symbol="SBIN",
            exchange="NSE",
            last_price=Decimal("800.00"),
            gtt_status="active",
            margin_blocked=Decimal("1500.00"),
        )
    )
    assert FundManager(USER).block_margin(Decimal("8000.00"), "position")[0]
    # Bought today (stamped in IST, later than either clock the T+1 catch-ups compare with), so
    # no settlement is due whatever the hour this runs at.
    today = datetime.now(IST).replace(tzinfo=None)
    db_session.add(
        SandboxPositions(
            user_id=USER,
            symbol="INFY",
            exchange="NSE",
            product="CNC",
            quantity=10,
            average_price=Decimal("800.00"),
            ltp=Decimal("800.00"),
            pnl=Decimal("0.00"),
            pnl_percent=Decimal("0.00"),
            accumulated_realized_pnl=Decimal("0.00"),
            today_realized_pnl=Decimal("0.00"),
            margin_blocked=Decimal("8000.00"),
            created_at=today,
            updated_at=today,
        )
    )
    db_session.commit()
    db_session.remove()
    return world


def _rows():
    """Every row of both accounts but the funds, as stored."""
    from database.sandbox_db import (
        SandboxGTT,
        SandboxHoldings,
        SandboxOrders,
        SandboxPositions,
        SandboxTrades,
        db_session,
    )

    db_session.remove()
    found = {}
    for model in (SandboxOrders, SandboxTrades, SandboxPositions, SandboxHoldings, SandboxGTT):
        for row in model.query.filter(model.user_id.in_((USER, OTHER))).all():
            found[(model.__tablename__, row.id)] = {
                column.name: getattr(row, column.name) for column in model.__table__.columns
            }
    db_session.remove()
    return found


@pytest.mark.parametrize("start", ["login", "analyze mode on"])
def test_orders_left_from_earlier_sessions_end_once_at_start(sandbox, monkeypatch, start):
    from database.sandbox_db import SandboxOrders
    from sandbox import catch_up_processor, position_manager

    world = _earlier_world()
    before = _rows()
    funds = _funds()

    if start == "login":  # the catch-up after every master contract download
        catch_up_processor.run_catch_up_tasks()
    else:
        position_manager.catchup_missed_settlements()

    # They stayed working, unseen in the book.
    for name in ("stop", "limit", "mis", "theirs"):  # placed four days back, at any hour
        status, reason, _when = _order(world[name])
        assert status == "cancelled" and reason in ENDED, name
    after = _rows()
    assert set(after) == set(before)
    ended = {world["stop"], world["limit"], world["mis"], world["theirs"]}
    changed = {key for key in before if before[key] != after[key]}
    assert {before[key]["orderid"] for key in changed} == ended  # nothing else moved
    for key in changed:
        moved = {name for name in after[key] if after[key][name] != before[key][name]}
        assert moved == {"order_status", "rejection_reason", "update_timestamp"}
        assert key[0] == SandboxOrders.__tablename__
    # The three blocks released and nothing else: the GTT and the position keep theirs.
    now = _funds()
    assert now["used"] == funds["used"] - Decimal("7790.00") == Decimal("9500.00")
    assert now["available"] == funds["available"] + Decimal("7790.00")
    assert (now["charges"], now["realized"]) == (funds["charges"], funds["realized"])
    assert _funds(OTHER)["used"] == 0

    if start == "login":  # once: a second start finds nothing to do
        again = _rows()
        catch_up_processor.run_catch_up_tasks()
        assert _rows() == again


def test_the_login_catch_up_releases_the_sessions_it_opened(sandbox, monkeypatch):
    """v0.25.0 resource audit: the catch-up after a login runs on the master contract's own
    thread, which no request teardown follows, and released none of the sessions it opened. The
    day end added its sandbox.db session (with the WAL files) and the calendar's to the other
    catch-ups', up to 23 descriptors a login, kept until the next garbage collection. They are
    released when it ends now, as the square-off sweep's are; the work is the same."""
    import threading

    from database import market_calendar_db, sandbox_db
    from sandbox import catch_up_processor

    left = _seed("SBIN", "NSE", datetime.now(IST) - timedelta(days=4), quantity=10)
    held: dict[str, bool] = {}

    def after_a_login():
        catch_up_processor.run_catch_up_tasks()
        held["sandbox.db"] = sandbox_db.db_session.registry.has()
        held["calendar"] = market_calendar_db.db_session.registry.has()

    thread = threading.Thread(target=after_a_login, name="master-contract")
    thread.start()
    thread.join(120)
    assert not thread.is_alive()
    assert held == {"sandbox.db": False, "calendar": False}
    assert _order(left)[0] == "cancelled" and _working() == []


def test_a_failing_day_end_never_stops_the_square_off_or_the_other_catch_ups(
    sandbox, monkeypatch, only_the_day_end
):
    """Each hook sits inside a larger step: the sweep's MIS square-off, and the catch-ups after
    it. A day end that breaks leaves them running, and the next sweep ends the order."""
    from database.sandbox_db import SandboxPositions, db_session
    from sandbox import catch_up_processor, position_manager
    from sandbox.fund_manager import FundManager
    from sudarshan.books import sandbox_day

    day_order = _seed("SBIN", "NSE", at("2026-12-14 10:00"), quantity=10)
    assert FundManager(USER).block_margin(Decimal("1600.00"), "MIS position")[0]
    db_session.add(
        SandboxPositions(
            user_id=USER,
            symbol="SBIN",
            exchange="NSE",
            product="MIS",
            quantity=10,
            average_price=Decimal("800.00"),
            ltp=Decimal("800.00"),
            pnl=Decimal("0.00"),
            pnl_percent=Decimal("0.00"),
            accumulated_realized_pnl=Decimal("0.00"),
            today_realized_pnl=Decimal("0.00"),
            margin_blocked=Decimal("1600.00"),
        )
    )
    db_session.commit()
    db_session.remove()

    def broken(now=None):
        raise RuntimeError("the day end broke")

    real = sandbox_day.end_day_orders
    monkeypatch.setattr(sandbox_day, "end_day_orders", broken)
    _sweep(monkeypatch, at("2026-12-14 15:31"))
    held = SandboxPositions.query.filter_by(user_id=USER, symbol="SBIN", product="MIS").first()
    assert held.quantity == 0  # squared off all the same
    db_session.remove()
    assert _order(day_order)[0] == "open"
    ran: list[str] = []
    monkeypatch.setattr(catch_up_processor, "catch_up_mis_squareoff", lambda: ran.append("mis"))
    monkeypatch.setattr(position_manager, "cleanup_expired_contracts", lambda: ran.append("expiry"))
    catch_up_processor.run_catch_up_tasks()
    position_manager.catchup_missed_settlements()
    assert ran == ["mis", "expiry"]

    monkeypatch.setattr(sandbox_day, "end_day_orders", real)
    _sweep(monkeypatch, at("2026-12-14 15:32"))
    assert _order(day_order)[:2] == ("cancelled", REASON)


# -- The decision itself ------------------------------------------------------------------------


def test_day_close_and_is_due(monkeypatch):
    from sudarshan.books.sandbox_day import day_close, ended_at_close, is_due

    monkeypatch.setenv("SESSION_EXPIRY_TIME", "03:00")
    placed, close, stop = at("2026-12-15 10:00"), at("2026-12-15 15:45"), at("2026-12-15 15:30")
    boundary = at("2026-12-15 03:00")
    assert day_close(placed, close, None) == close
    assert day_close(placed, close, stop) == stop  # the earlier of the two
    assert day_close(placed, None, stop) is None  # its exchange does not trade that day
    assert day_close(at("2026-12-15 15:45"), close, None) is None  # placed at the close
    assert not is_due(placed, at("2026-12-15 15:29:59"), stop, boundary)
    assert is_due(placed, at("2026-12-15 15:30"), stop, boundary)
    assert not is_due(placed, at("2026-12-16 02:59"), None, boundary)
    assert is_due(placed, at("2026-12-16 03:00"), None, at("2026-12-16 03:00"))
    # Which ended it (review 2, L2): its close, or the boundary after it was placed.
    assert ended_at_close(placed, stop)
    assert not ended_at_close(at("2026-12-15 16:00"), None)  # placed after the close
    assert not ended_at_close(at("2026-12-15 01:00"), stop)  # 03:00 came before its close
    monkeypatch.setenv("SESSION_EXPIRY_TIME", "04:30")
    assert not ended_at_close(at("2026-12-15 04:00"), stop)
    assert ended_at_close(at("2026-12-15 04:30"), stop)


def test_the_boundary_is_the_sandboxs_own(monkeypatch):
    from sudarshan.books.sandbox_day import last_boundary

    assert last_boundary(at("2026-12-15 02:59")) == at("2026-12-14 03:00")
    assert last_boundary(at("2026-12-15 03:00")) == at("2026-12-15 03:00")
    monkeypatch.setenv("SESSION_EXPIRY_TIME", "04:30")
    assert last_boundary(at("2026-12-15 16:00")) == at("2026-12-15 04:30")


def test_a_calendar_that_cannot_be_read_never_ends_an_order_early(sandbox, monkeypatch):
    import database.market_calendar_db as calendar
    from sudarshan.books.sandbox_day import due_orders

    calendar.clear_market_calendar_cache()  # a window read a moment ago would still answer
    monkeypatch.setattr(calendar, "Holiday", None)  # every lookup raises inside and answers None
    rows = [("1", USER, "SBIN", "NSE", at("2026-12-14 10:00").replace(tzinfo=None))]
    assert due_orders(rows, at("2026-12-14 15:31"), at("2026-12-14 03:00")) == {}
    assert due_orders(rows, at("2026-12-15 03:00"), at("2026-12-15 03:00")) == {
        USER: [("1", OVERNIGHT)]
    }


def _place(symbol: str, price_type: str, **terms) -> str:
    """An order placed through the sandbox's own order manager, as every surface places one: a
    delivery buy of 10 on NSE unless ``terms`` say otherwise."""
    from sandbox.order_manager import OrderManager

    order = {"symbol": symbol, "exchange": "NSE", "action": "BUY", "quantity": 10,
             "price_type": price_type, "product": "CNC", "strategy": "day end", **terms}  # fmt: skip
    ok, answer, _status = OrderManager(USER).place_order(order)
    assert ok, answer
    return answer["orderid"]


def _restamp(orderid: str, placed: datetime) -> None:
    """Move an order placed just now to ``placed`` (IST), as if placed then."""
    from sqlalchemy import update

    from database.sandbox_db import SandboxOrders, db_session

    db_session.execute(
        update(SandboxOrders)
        .where(SandboxOrders.orderid == orderid)
        .values(order_timestamp=placed.replace(tzinfo=None))
    )
    db_session.commit()
    db_session.remove()


def _next_boundary(now: datetime) -> datetime:
    """The 03:00 boundary after ``now``."""
    boundary = now.replace(hour=3, minute=0, second=0, microsecond=0)
    return boundary if boundary > now else boundary + timedelta(days=1)
