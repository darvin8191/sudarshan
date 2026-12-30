"""The sandbox fills a delivery sale only out of the shares there are, as a broker does (M6.9, E58).

It counted them when the sale was placed, and never again. A stop and a target for the same shares,
a target left working after an Exit, or an order changed to more shares, all filled: a delivery
position below zero with nothing in the holdings behind it, which delivery does not have. Positions
and Exit all read such a row as shares sold out of the holdings (cover.py), so it must be one.

Now the shares are counted once more when the sale's turn to fill comes, in the transaction that
claims it. A sale of more than are left sells those that are: a stop for the whole position still
closes the rest of it after a part was sold (refused whole, it left the rest with no stop). With none
left it ends as rejected, with the reason placing gives. Only a delivery (CNC) SELL is asked: an
intraday or overnight short, and every buy, fills as before.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CursorResult, update

from database.sandbox_db import SandboxHoldings, SandboxOrders, SandboxPositions, db_session
from sudarshan.books.exit_guard import IST
from sudarshan.books.sandbox_words import too_few_shares
from utils.keyed_locks import KeyedLocks
from utils.logging import get_logger

if TYPE_CHECKING:
    from sandbox.execution_engine import ExecutionEngine

    Fill = Callable[[ExecutionEngine, SandboxOrders, Decimal], None]

logger = get_logger(__name__)

#: One delivery sale of a share at a time, from the count to the position it changes. The engine
#: commits the trade first and the position after it, so a second sale between the two would count
#: the first one's shares again. Stdlib locks, as the engine's own: only database work is done here.
_sales = KeyedLocks(reentrant=True, name="sandbox-delivery-sale")


def is_delivery_sale(order: SandboxOrders) -> bool:
    """Whether an order sells shares for delivery (CNC)."""
    return bool(order.action == "SELL" and order.product == "CNC")


def one_sale_at_a_time(fill: Fill) -> Fill:
    """For ``ExecutionEngine._execute_order``: two delivery sales of one share never fill at once."""

    @functools.wraps(fill)
    def filled(engine: ExecutionEngine, order: SandboxOrders, execution_price: Decimal) -> None:
        if not is_delivery_sale(order):
            return fill(engine, order, execution_price)
        with _sales.hold((str(order.user_id), order.symbol, order.exchange)):
            return fill(engine, order, execution_price)

    return filled


def shares_left(order: SandboxOrders) -> int:
    """What a delivery sale can take, as placing counts it: the day's delivery position, which is
    below zero once some of the holding was sold, and the holding."""
    where = {"user_id": order.user_id, "symbol": order.symbol, "exchange": order.exchange}
    position = SandboxPositions.query.filter_by(product="CNC", **where).populate_existing().first()
    holding = SandboxHoldings.query.filter_by(**where).populate_existing().first()
    return (position.quantity if position else 0) + max(0, holding.quantity if holding else 0)


def can_fill(engine: ExecutionEngine, order: SandboxOrders) -> bool:
    """Whether this claimed fill may go on. A delivery sale of more shares than are left is cut to
    those, in the claim's own transaction: the trade, the charges and the position follow the order's
    quantity. With none left the claim is undone and the order ends as rejected, only while it still
    works (a cancel meanwhile stands), and the screens and alerts are told why.

    Called with the claim's write transaction open, so the rows read are as they stand.
    """
    from sandbox.execution_engine import PENDING_ORDER_STATUSES

    if not is_delivery_sale(order) or order.quantity <= (left := shares_left(order)):
        return True
    if left > 0:
        logger.info(
            f"Order {order.orderid}: {left} of its {order.quantity} shares were left to sell"
        )
        order.quantity = order.filled_quantity = left  # type: ignore[assignment]  # mapped columns
        return True
    reason = too_few_shares(str(order.symbol), int(order.quantity), left)
    db_session.rollback()
    ended: CursorResult = db_session.execute(  # type: ignore[assignment]
        update(SandboxOrders)
        .where(
            SandboxOrders.id == order.id,
            SandboxOrders.order_status.in_(PENDING_ORDER_STATUSES),
        )
        .values(
            order_status="rejected",
            rejection_reason=reason,
            pending_quantity=0,
            update_timestamp=datetime.now(IST),
        ),
        execution_options={"synchronize_session": False},
    )
    db_session.commit()
    if ended.rowcount == 1:
        logger.info(f"Order {order.orderid} rejected at its fill: {reason}")
        engine._publish_order_update_event(order, order_status="rejected", rejection_reason=reason)
    return False
