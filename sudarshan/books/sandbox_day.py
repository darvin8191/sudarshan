"""The sandbox ends its day orders when their session closes, as Upstox does (v0.25.0).

Every order Upstox takes is a day order: an order still working when its exchange's session
closes (open, or a stop waiting for its trigger) is cancelled. The sandbox cancelled only its MIS
orders, at the square-off, and kept every other order working overnight and on later days. Its
order book shows the current session's orders only (since ``SESSION_EXPIRY_TIME``, 03:00 by
default) and Cancel all cancels from that book, so an order from an earlier session went on
working where the trader could neither see it nor cancel it.

When an order ends (IST):

- At the close of its exchange on the day it was placed, from the platform's market calendar
  (``database.market_calendar_db.get_effective_session_window``, holidays and special sessions
  included): by default NSE and BSE 15:30, NFO and BFO 15:45 from 7 Dec 2026 (15:40 before),
  CDS and BCD 17:00, MCX 23:55.
- An expiring NFO or BFO contract, on its expiry day, at the contract's stop when that comes
  first (``sandbox.position_manager.expiry_close_time``: from 7 Dec 2026 15:30 for an index's
  contract, 15:45 for a stock's).
- An order placed at or after that moment, or on a day its exchange does not trade (a weekend, a
  holiday, an exchange the calendar has no hours for), at the sandbox's next session boundary
  (``sandbox.session_boundary``), the moment the order book stops showing it. Every order placed
  before the last boundary ends there; that is what ends, once, the orders an install already
  carries from earlier sessions.

Any product: an MIS order has normally been cancelled by the square-off before its close. A
crypto order is left alone (a round-the-clock venue keeps an order until it is cancelled). A GTT
is not an order (``SandboxGTT``) and stays; the order a GTT places when it fires is a day order.

How an order ends: ``OrderManager.cancel_order`` with its reason, so as every cancel does, in one
commit: status cancelled, the reason in ``rejection_reason``, the margin the order blocked
released; then its risk-gate claims end and an ``order_update`` goes to the open screens and the
alerts. The reason is ``sandbox_words.DAY_ORDER_ENDED`` ("Ended at the close: ...") for an order
its close ended, and ``sandbox_words.day_order_ended_overnight`` ("Ended at 03:00: it was placed
while the market was closed, ...") for one the session boundary ended (v0.25.0 review 2, L2: it
named a close the order never saw). Nothing filled, so nothing is charged. Before an account's
orders end, its margin is reconciled once (``reconcile_margin``, which counts what working orders
hold from v0.25.0): an earlier reconciliation that did not count them released what they held,
and ending such an order would otherwise release it a second time, or be refused and leave it
working.

Where it runs, on the clocks the sandbox already keeps: the square-off scheduler's sweep, each
minute while Analyze mode is on (``sandbox/squareoff_manager.py``), and the catch-ups at every
login and when Analyze mode starts (``sandbox/catch_up_processor.py``,
``sandbox.position_manager.catchup_missed_settlements``). No thread or job of its own.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from utils.logging import get_logger

logger = get_logger(__name__)

IST = ZoneInfo("Asia/Kolkata")
#: The exchanges whose expiring contracts stop on their expiry day at the regime's stop.
FO_EXCHANGES = frozenset({"NFO", "BFO"})


def day_close(placed: datetime, close: datetime | None, stop: datetime | None) -> datetime | None:
    """When an order placed at ``placed`` ends at a close: ``close``, its exchange's close that
    day (None when it does not trade), or its contract's ``stop`` when that comes first. None
    when it was placed at or after that moment: then only the session boundary ends it."""
    end = close if close is None or stop is None else min(close, stop)
    if end is None or placed >= end:
        return None
    return end


def is_due(placed: datetime, now: datetime, close: datetime | None, boundary: datetime) -> bool:
    """Whether the day of an order placed at ``placed`` is over at ``now``: its ``close``
    (``day_close``) has come, or it was placed before ``boundary``, the sandbox's last session
    boundary."""
    return placed < boundary or (close is not None and now >= close)


def ended_at_close(placed: datetime, close: datetime | None) -> bool:
    """Whether the day of an order placed at ``placed`` ended at its ``close`` (``day_close``)
    rather than at the first session boundary after it was placed: it was placed while its
    market was closed otherwise (after its close, on a day it does not trade, or before the
    boundary of a trading day), and its reason says so (v0.25.0 review 2, L2)."""
    return close is not None and close <= last_boundary(placed) + timedelta(days=1)


def last_boundary(now: datetime) -> datetime:
    """The sandbox's last session boundary at or before ``now``, in IST: ``SESSION_EXPIRY_TIME``
    as the MIS catch-up and the daily P&L reset read it (``sandbox.session_boundary``)."""
    from sandbox.session_boundary import last_session_expiry_utc

    naive_utc = last_session_expiry_utc(os.getenv("SESSION_EXPIRY_TIME", "03:00"), now)
    return naive_utc.replace(tzinfo=UTC).astimezone(IST)


def close_of(day: date, exchange: str) -> datetime | None:
    """The exchange's close on ``day`` from the market calendar, or None when it does not trade
    that day (or the calendar cannot say: the order then ends at the boundary, never early)."""
    from database.market_calendar_db import get_effective_session_window

    window = get_effective_session_window(day, exchange)
    if not window:
        return None
    return datetime.fromtimestamp(int(window["end_ms"]) / 1000, IST)


def stop_of(day: date, exchange: str, symbol: str) -> datetime | None:
    """When an NFO or BFO contract expiring on ``day`` stops trading that day, or None."""
    if exchange not in FO_EXCHANGES:
        return None
    from sandbox.position_manager import expiry_close_time, get_contract_expiry

    expiry = get_contract_expiry(symbol, exchange)
    if expiry != day:
        return None
    return datetime.combine(day, expiry_close_time(expiry, exchange, symbol), tzinfo=IST)


def placed_at(stamp: datetime) -> datetime:
    """An order's ``order_timestamp`` in IST. The sandbox writes the IST wall clock and the
    database keeps it without a zone (``order_manager.place_order``)."""
    return stamp.astimezone(IST) if stamp.tzinfo else stamp.replace(tzinfo=IST)


def due_orders(
    rows,
    now: datetime,
    boundary: datetime,
    close: Callable[[date, str], datetime | None] = close_of,
    stop: Callable[[date, str, str], datetime | None] = stop_of,
) -> dict[str, list[tuple[str, str]]]:
    """Of working orders as (orderid, user_id, symbol, exchange, order_timestamp), those whose day
    is over at ``now``, by account, in the order given, each with the reason it ends with: at its
    close, or at the session boundary for one placed while its market was closed
    (``ended_at_close``). A crypto order is never one."""
    from sudarshan.books.sandbox_words import DAY_ORDER_ENDED, day_order_ended_overnight
    from utils.constants import CRYPTO_EXCHANGES

    overnight = day_order_ended_overnight(boundary.astimezone(IST).strftime("%H:%M"))
    closes: dict[tuple[date, str], datetime | None] = {}
    due: dict[str, list[tuple[str, str]]] = {}
    for orderid, user_id, symbol, exchange, stamp in rows:
        exchange = str(exchange or "").upper()
        if exchange in CRYPTO_EXCHANGES or stamp is None:
            continue
        placed = placed_at(stamp)
        day = placed.date()
        if (day, exchange) not in closes:
            closes[(day, exchange)] = close(day, exchange)
        ends = day_close(placed, closes[(day, exchange)], stop(day, exchange, str(symbol or "")))
        if is_due(placed, now, ends, boundary):
            reason = DAY_ORDER_ENDED if ended_at_close(placed, ends) else overnight
            due.setdefault(user_id, []).append((orderid, reason))
    return due


def end_day_orders(now: datetime | None = None) -> int:
    """End every working sandbox order whose day is over; the number ended.

    Never raises: a failure is logged, and what it did not reach is tried at the next sweep.
    """
    try:
        return _end_day_orders(now or datetime.now(IST))
    except Exception:
        logger.exception("Could not end the sandbox's day orders; the next sweep tries again")
        return 0


def _end_day_orders(now: datetime) -> int:
    from database.sandbox_db import SandboxOrders, db_session
    from sandbox.order_manager import _PENDING_STATUSES

    rows = (
        db_session.query(
            SandboxOrders.orderid,
            SandboxOrders.user_id,
            SandboxOrders.symbol,
            SandboxOrders.exchange,
            SandboxOrders.order_timestamp,
        )
        .filter(SandboxOrders.order_status.in_(_PENDING_STATUSES))
        .order_by(SandboxOrders.id)
        .all()
    )
    ended = 0
    for user_id, orderids in due_orders(rows, now, last_boundary(now)).items():
        ended += _end(user_id, orderids)
    return ended


def _end(user_id: str, due: list[tuple[str, str]]) -> int:
    """End one account's due orders, each with its reason, its margin reconciled first; the
    number ended."""
    from sandbox.fund_manager import reconcile_margin
    from sandbox.order_manager import OrderManager

    reconcile_margin(user_id, auto_fix=True)
    manager = OrderManager(user_id)
    ended = 0
    for orderid, reason in due:
        ok, answer, _status = manager.cancel_order(orderid, reason=reason)
        if ok:
            ended += 1
            logger.info(f"Sandbox order {orderid} ended with its session (a day order)")
        else:
            # Filled or cancelled since it was read, or its release was refused (logged there).
            logger.info(
                f"Sandbox order {orderid} was not ended with its session: {answer.get('message')}"
            )
    return ended
