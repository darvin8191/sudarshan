"""What Telegram says of a GTT: placed, changed, cancelled, fired or expired (E70).

The order alert (services/telegram_alert_service.py) had words for every kind of order but this
one: a GTT placed was "Order Update" and the time, and a change or a removal from the app's own
page reached nobody, because the page names no account in Live (blueprints/orders.py does now).

A cancel names a GTT by its number alone, which says nothing to a trader. What it was is read from
OpenAlgo's own log of what it placed and changed (``order_logs``, the sandbox's
``analyzer_logs``). One placed in Upstox's own app is in neither: its number is then all there is.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from sudarshan.alerts.messages import CURRENCY_EXCHANGES, money, quantity
from sudarshan.books.telegram_words import markdown_safe, placed_symbol_line
from utils.logging import get_logger

logger = get_logger(__name__)

TITLES = {
    "placegttorder": "GTT placed",
    "modifygttorder": "GTT changed",
    "cancelgttorder": "GTT cancelled",
    "gtttriggered": "GTT triggered",
    "gttexpired": "GTT expired",
}
#: The log rows that say what a GTT is for: the newest one that names it.
_SAYS_WHAT = ("placegttorder", "modifygttorder")


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _number_of(request: Mapping[str, Any], response: Mapping[str, Any]) -> str:
    return str(response.get("trigger_id") or request.get("trigger_id") or "").strip()


def as_placed(number: str, sandbox: bool) -> dict[str, Any]:
    """The request a GTT was placed or last changed with; empty when OpenAlgo has none on record
    or its log could not be read."""
    if not number:
        return {}
    if sandbox:
        from database.analyzer_db import AnalyzerLog as Log
        from database.analyzer_db import db_session
    else:
        from database.apilog_db import OrderLog as Log
        from database.apilog_db import db_session
    try:
        rows = (
            Log.query.filter(
                Log.api_type.in_(_SAYS_WHAT),
                Log.request_data.contains(number, autoescape=True)
                | Log.response_data.contains(number, autoescape=True),
            )
            .order_by(Log.id.desc())
            .limit(5)
            .all()
        )
        for row in rows:
            request, response = json.loads(row.request_data), json.loads(row.response_data)
            # The number whole, and of a request that went through.
            if response.get("status") == "success" and _number_of(request, response) == number:
                return request
    except Exception:
        logger.exception("What a GTT was for could not be read from the order log")
    finally:
        db_session.remove()
    return {}


def _asks(about: Mapping[str, Any]) -> str:
    """'SELL 40 at trigger ₹98.00', or 'SELL 40 at trigger ₹98.00 or ₹110.00' for one with two."""
    places = 4 if str(about.get("exchange") or "").upper() in CURRENCY_EXCHANGES else 2
    prices = about.get("trigger_prices") or [
        about.get("triggerprice_sl"), about.get("triggerprice_tg"), about.get("trigger_price"),
    ]  # fmt: skip
    at = " or ".join(money(_number(each), places) for each in prices if _number(each) > 0)
    units = int(_number(about.get("quantity")))
    what = f"{about.get('action') or ''} {quantity(units) if units else ''}".strip().upper()
    if what and at:
        return f"{what} at trigger {at}"
    return what or (f"Trigger: {at}" if at else "")


def lines(order_type: str, request: Mapping[str, Any], response: Mapping[str, Any]) -> list[str]:
    """The alert's lines for a GTT: the contract, what it does and when, where, and its number."""
    number = _number_of(request, response)
    about: Mapping[str, Any] = request
    if not request.get("symbol"):
        about = as_placed(number, sandbox=response.get("mode") == "analyze")
    said = []
    if about.get("symbol"):
        said.append(placed_symbol_line(dict(about)))
    if asks := _asks(about):
        said.append(asks)
    where = [str(about.get(each) or "").strip() for each in ("exchange", "product")]
    if any(where):
        said.append(markdown_safe(", ".join(each for each in where if each)))
    if response.get("status") != "success":
        said.append(markdown_safe(str(response.get("message") or "It did not go through.")))
    if number:
        said.append(f"GTT ID: `{number.replace('`', '')}`")
    if order_type == "gtttriggered" and response.get("orderid"):
        said.append(f"Order ID: `{response['orderid']}`")
    return said
