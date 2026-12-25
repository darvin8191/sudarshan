"""The sandbox converts a position as Upstox does (M6.9): the quantity moves from the Intraday row to
the row that is kept, at the price it was taken at, with the margin of the new product.

Done with the sandbox's own parts and in one commit: its locks for both positions (the ones an
order holds) and the one a fill takes, its margin rule (``FundManager.calculate_margin_required``) and
its guarded funds change (``stage_margin_delta``), so the funds and the positions always agree
(``reconcile_margin``). Nothing is bought or sold: no order, no trade, no charge, and today's
booked P&L stays on the row that booked it.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sudarshan.books.exit_guard import IST
from utils.logging import get_logger

logger = get_logger(__name__)

DONE, REFUSED = "done", "refused"
PAISA = Decimal("0.01")


def convert_position(
    user_id: str, exchange: str, symbol: str, held_as: str, wanted: str, moved: int
) -> tuple[str, str]:
    """Move ``moved`` (signed: + bought, - sold) from ``held_as`` to ``wanted``.

    Returns:
        ``("done", "")``, or ``("refused", why)`` with nothing changed.
    """
    from sandbox.execution_engine import ExecutionEngine
    from sandbox.position_locks import LockBusy, position_lock

    try:
        with (
            position_lock(user_id, exchange, symbol, held_as),
            position_lock(user_id, exchange, symbol, wanted),
            ExecutionEngine._position_lock,
        ):
            return _move(user_id, exchange, symbol, held_as, wanted, moved)
    except LockBusy:
        return REFUSED, "another order for it is still being processed. Try again in a moment"


def _move(
    user_id: str, exchange: str, symbol: str, held_as: str, wanted: str, moved: int
) -> tuple[str, str]:
    from database.sandbox_db import SandboxPositions, db_session
    from sandbox.fund_manager import FundManager

    quantity = abs(moved)
    try:
        rows = {
            row.product: row
            for row in SandboxPositions.query.filter_by(
                user_id=user_id, symbol=symbol, exchange=exchange
            )
            .populate_existing()
            .all()
        }
        source, target = rows.get(held_as), rows.get(wanted)
        held = int(source.quantity or 0) if source is not None else 0
        if held == 0 or (held > 0) != (moved > 0) or quantity > abs(held):
            return REFUSED, "the position changed a moment ago"
        kept = int(target.quantity or 0) if target is not None else 0
        if kept and (kept > 0) != (moved > 0):
            return REFUSED, f"it is held the other way in {wanted}"
        price = Decimal(str(source.average_price))
        funds = FundManager(user_id)
        needed, _why = funds.calculate_margin_required(
            symbol, exchange, wanted, quantity, price, "BUY" if moved > 0 else "SELL"
        )
        if needed is None:
            return REFUSED, "its margin could not be worked out"
        needed = needed.quantize(PAISA)
        blocked = Decimal(str(source.margin_blocked or 0))
        freed = blocked
        if quantity < abs(held):
            freed = (blocked * quantity / abs(held)).quantize(PAISA)
        ok, said = funds.stage_margin_delta(needed - freed, f"Converted {symbol} to {wanted}")
        if not ok:
            db_session.rollback()
            short = said.startswith("Insufficient funds")
            more = f"it needs ₹{needed - freed:,.2f} more margin than is available"
            return REFUSED, more if short else "its margin could not be moved"
        if target is None:
            target = SandboxPositions(
                user_id=user_id,
                symbol=symbol,
                exchange=exchange,
                product=wanted,
                quantity=0,
                average_price=price,
                accumulated_realized_pnl=Decimal("0.00"),
                today_realized_pnl=Decimal("0.00"),
                margin_blocked=Decimal("0.00"),
                created_at=datetime.now(IST),
            )
            db_session.add(target)
        if kept:
            worth = abs(kept) * Decimal(str(target.average_price)) + quantity * price
            target.average_price = worth / (abs(kept) + quantity)
            target.margin_blocked = Decimal(str(target.margin_blocked or 0)) + needed
        else:
            target.average_price = price
            target.margin_blocked = needed
        target.quantity = kept + moved
        target.ltp = source.ltp
        # The figures that follow the price are the sandbox's own to work out, at its next look.
        target.pnl = target.pnl_percent = Decimal("0.00")
        source.quantity = held - moved
        source.margin_blocked = blocked - freed
        if source.quantity == 0:
            source.pnl = source.today_realized_pnl or Decimal("0.00")
            source.pnl_percent = Decimal("0.00")
        db_session.commit()
        return DONE, ""
    except Exception:
        db_session.rollback()
        logger.exception("A sandbox position could not be converted")
        return REFUSED, "the sandbox could not move it"
    finally:
        db_session.remove()
