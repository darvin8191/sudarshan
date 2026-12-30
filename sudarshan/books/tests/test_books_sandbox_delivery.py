"""A delivery sale in the sandbox fills only out of the shares there are (M6.9, E58).

It was counted when it was placed and never again, so a stop and a target for the same shares, or a
target left working after an Exit, both filled: a delivery position below zero with nothing in the
holdings behind it, which no broker has. Everything that reads such a row as shares sold out of
the holdings (the Positions page, Exit all) rests on this rule.

The real sandbox tables, fill engine and funds on a throwaway database; no price is fetched and no
clock decides anything: each order is filled by name, as a price that reached it would.
"""

from __future__ import annotations

import itertools
from datetime import datetime
from decimal import Decimal

import pytest
from test_books_sandbox_day import (  # noqa: F401 - the real sandbox, a throwaway file, no network
    USER,
    _no_outside_connection,
    _order,
    sandbox,
)

_ids = itertools.count(1)


def _held(position: int = 0, holding: int = 0, product: str = "CNC") -> None:
    from database.sandbox_db import SandboxHoldings, SandboxPositions, db_session

    if position:
        db_session.add(
            SandboxPositions(
                user_id=USER, symbol="SBIN", exchange="NSE", product=product, quantity=position,
                average_price=Decimal("800"), ltp=Decimal("800"), pnl=Decimal("0"),
                pnl_percent=Decimal("0"), accumulated_realized_pnl=Decimal("0"),
                margin_blocked=Decimal("0"), created_at=datetime.now(),
            )
        )  # fmt: skip
    if holding:
        db_session.add(
            SandboxHoldings(
                user_id=USER, symbol="SBIN", exchange="NSE", quantity=holding,
                average_price=Decimal("700"), ltp=Decimal("800"), pnl=Decimal("0"),
                pnl_percent=Decimal("0"), settlement_date=datetime.now().date(),
            )
        )  # fmt: skip
    db_session.commit()
    db_session.remove()


def _working(quantity: int, *, stop: bool = False, action="SELL", product="CNC") -> str:
    """An order the sandbox took, still working: a stop or a limit."""
    from sqlalchemy import null

    from database.sandbox_db import SandboxOrders, db_session

    orderid = f"2658{next(_ids):010d}"
    db_session.add(
        SandboxOrders(
            orderid=orderid, user_id=USER, strategy="", symbol="SBIN", exchange="NSE",
            action=action, quantity=quantity, price=None if stop else Decimal("840"),
            trigger_price=Decimal("780") if stop else None, price_type="SL-M" if stop else "LIMIT",
            product=product, order_status="trigger pending" if stop else "open", filled_quantity=0,
            pending_quantity=quantity, margin_blocked=null(), order_timestamp=datetime.now(),
        )
    )  # fmt: skip
    db_session.commit()
    db_session.remove()
    return orderid


def _fill(orderid: str, price: str) -> None:
    from database.sandbox_db import SandboxOrders, db_session
    from sandbox.execution_engine import ExecutionEngine

    db_session.remove()
    order = SandboxOrders.query.filter_by(orderid=orderid).first()
    ExecutionEngine()._execute_order(order, Decimal(price))
    db_session.remove()


def _now() -> tuple[int, int]:
    """The delivery position's quantity, and how many trades there are."""
    from database.sandbox_db import SandboxPositions, SandboxTrades, db_session

    db_session.remove()
    row = SandboxPositions.query.filter_by(user_id=USER, symbol="SBIN").first()
    found = (row.quantity if row else 0, SandboxTrades.query.filter_by(user_id=USER).count())
    db_session.remove()
    return found


def _money() -> Decimal:
    from database.sandbox_db import SandboxFunds, db_session

    db_session.remove()
    found = SandboxFunds.query.filter_by(user_id=USER).first().available_balance
    db_session.remove()
    return found


NONE_LEFT = (
    "You have no SBIN left to sell in Delivery (CNC), so nothing was sold. To sell first and buy "
    "back the same day, choose Intraday (MIS)."
)


def test_the_target_beside_a_stop_that_filled_is_refused_not_sold_again(sandbox):  # noqa: F811
    _held(position=40)
    stop, target = _working(40, stop=True), _working(40)
    _fill(stop, "779")
    assert _order(stop)[0] == "complete" and _now() == (0, 1)
    before = _money()
    sandbox.events.clear()
    _fill(target, "841")
    assert _order(target)[:2] == ("rejected", NONE_LEFT)
    # No short, no trade, no charge; and the screens and Telegram hear of it with the reason.
    assert _now() == (0, 1) and _money() == before
    [told] = [event for event in sandbox.events if getattr(event, "orderid", "") == target]
    assert (told.order_status, told.rejection_reason) == ("rejected", NONE_LEFT)


def test_shares_in_the_holdings_are_sold_once(sandbox):  # noqa: F811
    _held(holding=40)
    first, second = _working(40), _working(10)
    _fill(first, "841")
    # Until it settles the sale stands as a delivery position below zero: that is what it means.
    assert _order(first)[0] == "complete" and _now() == (-40, 1)
    _fill(second, "842")
    assert _order(second)[:2] == ("rejected", NONE_LEFT) and _now() == (-40, 1)


def _sold(orderid: str) -> tuple:
    """The order's status, its quantity and what it filled, and the quantity its trade names."""
    from database.sandbox_db import SandboxOrders, SandboxTrades, db_session

    db_session.remove()
    row = SandboxOrders.query.filter_by(orderid=orderid).first()
    trade = SandboxTrades.query.filter_by(orderid=orderid).first()
    found = (row.order_status, row.quantity, row.filled_quantity, trade.quantity)
    db_session.remove()
    return found


@pytest.mark.parametrize("sold", [50, 90], ids=["a target of half", "most of it by hand"])
def test_a_stop_for_the_whole_position_closes_what_is_left_of_it(sandbox, sold):  # noqa: F811
    """The second look of the review (S1): refused whole, it left the rest open with no stop."""
    _held(position=100)
    part, stop = _working(sold), _working(100, stop=True)
    _fill(part, "841")
    before = _money()
    sandbox.events.clear()
    _fill(stop, "779")
    left = 100 - sold
    assert _sold(stop) == ("complete", left, left, left) and _now() == (0, 2)
    # Charged for what it sold, as a sale of that many alone is.
    from database.sandbox_db import SandboxOrders
    from sandbox.execution_engine import ExecutionEngine

    row = SandboxOrders.query.filter_by(orderid=stop).first()
    assert _money() == before - ExecutionEngine._charges_for_fill(row, Decimal("779")).total
    told = {getattr(event, "quantity", None) for event in sandbox.events}
    assert told <= {left, None} and left in told


def test_a_sale_out_of_both_the_day_and_the_holdings_stops_at_none(sandbox):  # noqa: F811
    _held(position=30, holding=10)
    first, second, third = _working(25), _working(25), _working(1)
    _fill(first, "841")
    _fill(second, "842")
    assert _sold(second) == ("complete", 15, 15, 15) and _now() == (-10, 2)
    _fill(third, "843")
    assert _order(third)[:2] == ("rejected", NONE_LEFT) and _now() == (-10, 2)


@pytest.mark.parametrize("product", ["MIS", "NRML"])
def test_an_intraday_short_is_as_it_was(sandbox, product):  # noqa: F811
    short = _working(10, product=product)
    _fill(short, "841")
    assert _order(short)[0] == "complete" and _now() == (-10, 1)


def test_a_delivery_buy_is_as_it_was(sandbox):  # noqa: F811
    buy = _working(10, action="BUY")
    _fill(buy, "800")
    assert _order(buy)[0] == "complete" and _now() == (10, 1)


def test_an_order_cancelled_meanwhile_stays_cancelled(sandbox, monkeypatch):  # noqa: F811
    """Cancelled between the count and the refusal: the cancel is what became of it."""
    from database.sandbox_db import SandboxOrders, db_session
    from sudarshan.books import sandbox_delivery

    target = _working(40)

    def cancelled_too(symbol, quantity, left):
        db_session.rollback()
        SandboxOrders.query.filter_by(orderid=target).update({"order_status": "cancelled"})
        db_session.commit()
        return NONE_LEFT

    monkeypatch.setattr(sandbox_delivery, "too_few_shares", cancelled_too)
    sandbox.events.clear()
    _fill(target, "841")
    assert _order(target)[0] == "cancelled" and sandbox.events == []


def test_two_sales_that_fill_in_the_same_instant_sell_the_shares_once(sandbox, monkeypatch):  # noqa: F811
    """The trade is committed before the position is: a second sale's fill, started between the two,
    counted the first one's shares again."""
    import threading

    from sandbox.execution_engine import ExecutionEngine

    _held(position=40)
    orders = [_working(40, stop=True), _working(40)]
    between, second_done = threading.Event(), threading.Event()
    real = ExecutionEngine._update_position

    def slow(self, order, price):
        if not between.is_set():
            between.set()  # the first trade is in the book, its position is not
            second_done.wait(1.5)
        return real(self, order, price)

    monkeypatch.setattr(ExecutionEngine, "_update_position", slow)

    def second():
        between.wait(20)
        _fill(orders[1], "841")
        second_done.set()

    threads = [
        threading.Thread(target=_fill, args=(orders[0], "779")),
        threading.Thread(target=second),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    assert [_order(orderid)[0] for orderid in orders] == ["complete", "rejected"]
    assert _now() == (0, 1)
