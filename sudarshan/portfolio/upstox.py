"""Reading the owner's Upstox account on the Analytics Token (M7.1 to M7.4, design 3.1 to 3.3).

Seven parts, each its own API with its own budget: holdings, positions, MTF positions, funds and
mutual funds (the Upstox tab), and the day's orders and trades (read for the family and the journal; the
portfolio page does not show them). All are GETs with ``Authorization: Bearer``, a 10 second timeout and no redirects.
``funds`` is the money of the trading account; ``mutual_funds`` the fund units held there (D27).

* **Numbers.** The answer is parsed with ``Decimal`` for every fraction, and each figure becomes
  paise, ``qty_u`` or ``price_u`` at the parser, half away from zero. A float never reaches the
  store or the phone.
* **Single flight, five seconds of memory.** A part read less than ``max_age`` seconds ago (5 by
  default) is answered from memory; two phones cost one read, and a read in flight is shared.
* **Words, not codes.** A 401, a 429, a 423, a timeout and a 5xx each end in a sentence the owner
  can act on, with the time of the figures that are still shown. The last good figures are always
  kept; a part with none says "unavailable", never zeros.
* **Funds window.** No funds read between 00:00 and 05:30 IST by this service's own clock; a 423
  at any other hour is handled the same way.
* **429.** That API rests for 60 seconds.
* **401.** A refused read pauses until the token file changes or it is asked again (below): the
  same token is shared with other services and a guess would only be refused. Which reads pause
  follows the read (v0.17.0 verification V1): a 401 on holdings or positions (``JUDGES``, the reads
  the token is known to make) means Upstox refused the token itself, so every read pauses, here and
  in the report reader (``stopped``, ``refused``); a 401 on any other read (MTF, funds, the day's
  orders or trades, a report) may only mean that this token may not make that read, so that read
  alone pauses and says so in its own words, never that the token was refused. Such a 401 that
  lands while Upstox refuses that very token file at holdings or positions is that refusal, and a
  batch's words are settled once all its answers are in (``book``), so one refresh of the tab never
  says both (v0.17.0 review M1). Before a 401 on another read is worded, it is settled whether
  Upstox still accepts the token (``judge``, v0.18.0 verification V2): a holdings or positions read
  of that token file answered since the refused read was sent says so; else one holdings read goes,
  single flight and through the budget, and its 401 makes the refusal the token's. Only a read
  Upstox refused alone while it accepted the token says the rest of the tab is not affected; one
  refused while that could not be told says nothing about the rest. A try refused again is
  settled afresh the same way, never by the verdict found before it was sent: the token may have
  stopped since (v0.18.0, two faults in a row).
* **Asked again** (verification V2). While Upstox refuses the token itself, one holdings read is
  let through (``ask_again``) at most every 15 minutes in market hours, else at a trading day's
  08:00 or 15:45 or the next session's start, whichever comes first (the token check's job,
  ``probe.retry_step``, review L1). Its 200 ends every pause.
* **A read refused alone is asked again too** (review M2), by whoever reads it next once its time
  has come, through the budget: first at the token's retry time (``probe.next_try``), so a
  passing fault clears itself; once that try is refused too, at the next trading day's 08:00, one
  call a day while the refusal is real. The first read sent then is the try (``sending``); any
  200 to that read ends its pause (``answered``). Its words say when it is asked again
  (``again_words``).
* **A 403 on the mutual funds** (D27) is that same refusal alone: Upstox takes that read only from
  the registered address and only for a token that may make it, and nobody has verified that this
  one may. It pauses the read as a 401 refused alone does, in the same words, with nothing asked of
  the token; every other part stays as it is.
* **The token check.** Each holdings or positions read Upstox answers is told to ``on_verdict``
  (``probe.heard``): accepted (200) or refused (401), with the token file's signature.
* **The token** is read from its file for every call and is never logged or kept in a message.

Prices, values and P&L between reads come from ticks (design 3.4), never from this module.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from .budget import OWNER, PAUSE_S, Budget
from .core.days import IST_OFFSET_MS, MS_PER_DAY, day_of_instant, to_date
from .core.kinds import PRICE_SCALE, QTY_SCALE, UPSTOX_PARTS
from .core.words import date_short

log = logging.getLogger("sudarshan.portfolio.upstox")

TIMEOUT_S = httpx.Timeout(10.0)
MAX_AGE_S = 5
MAX_AGE_MS = MAX_AGE_S * 1000
FAILED_REUSE_MS = 2000  # a failed read is not repeated for two seconds
FUNDS_OPENS_MIN = 5 * 60 + 30  # IST minutes after midnight; no funds read before this
TOKEN_MIN = 16
PATHS = {
    "holdings": ("/v2/portfolio/long-term-holdings", {}),
    "positions": ("/v2/portfolio/short-term-positions", {}),
    "mtf": ("/v3/portfolio/mtf-positions", {}),
    "funds": ("/v3/user/get-funds-and-margin", {"Api-Version": "3.0"}),
    "mutual_funds": ("/v2/mf/holdings", {}),
    "orders": ("/v2/order/retrieve-all", {}),
    "trades": ("/v2/order/trades/get-trades-for-day", {}),
}
assert set(PATHS) == set(UPSTOX_PARTS)
#: The budget's name for a part's API where the part's own name is taken: the reports reader keeps
#: Upstox's trade history (a different API) under ``trades``, so the day's trades have their own.
API_OF = {"trades": "day_trades"}
#: The reads the Analytics Token is known to make (the Upstox tab shows them). Only their answers
#: say whether Upstox accepts the token: nobody has verified that it may read the others.
JUDGES = ("holdings", "positions")
RATE_CODE = "UDAPI10005"
WORDS = {
    "token_missing": "SUDARSHAN cannot find its Upstox token on this server. Check the server; "
    "nothing needs changing in the Upstox app.",
    "token_refused": "Upstox did not accept SUDARSHAN's read-only token, so the Upstox tab cannot "
    "be read now. The token is shared with TRINETRA: do not create a new one in the Upstox app; "
    "check the server first.",
    "slow": "Upstox asked SUDARSHAN to slow down.",
    "silent": "Upstox did not answer.",
    "refused": "Upstox did not accept this request.",
    "unreadable": "Upstox sent an answer SUDARSHAN could not read.",
    "busy": "SUDARSHAN is reading Upstox as often as it allows.",
    "window": "Upstox does not give funds between midnight and 5:30 AM.",
    "window_none": "Funds are available from 5:30 AM.",
    "held_back": "SUDARSHAN is keeping its Upstox reads for the account owner just now.",
    # A read Upstox refused alone (v0.17.0 verification V1): the token reads everything else.
    "not_allowed_mtf": "Upstox did not let SUDARSHAN's read-only token read your MTF positions; "
    "the rest of the Upstox tab is not affected.",
    "not_allowed_funds": "Upstox did not let SUDARSHAN's read-only token read your funds; the "
    "rest of the Upstox tab is not affected.",
    "not_allowed_mutual_funds": "Upstox did not let SUDARSHAN's read-only token read your mutual "
    "funds; the rest of the Upstox tab is not affected.",
    "not_allowed_orders": "Upstox did not let SUDARSHAN's read-only token read the day's orders; "
    "the Upstox tab is not affected.",
    "not_allowed_trades": "Upstox did not let SUDARSHAN's read-only token read the day's trades; "
    "the Upstox tab is not affected.",
    # The same, while it is not known whether Upstox still accepts the token (v0.18.0 verification
    # V2: the holdings read that would tell could not be made): nothing is said about the rest.
    "unsure_mtf": "Upstox did not let SUDARSHAN's read-only token read your MTF positions.",
    "unsure_funds": "Upstox did not let SUDARSHAN's read-only token read your funds.",
    "unsure_mutual_funds": "Upstox did not let SUDARSHAN's read-only token read your mutual funds.",
    "unsure_orders": "Upstox did not let SUDARSHAN's read-only token read the day's orders.",
    "unsure_trades": "Upstox did not let SUDARSHAN's read-only token read the day's trades.",
}


class Unreadable(Exception):
    """The answer did not have the shape of the part."""


# ---- numbers ---------------------------------------------------------------------------------
def _decimal(value) -> Decimal | None:
    if value is None or value.__class__ is bool:
        return None
    if isinstance(value, Decimal):
        found = value
    elif isinstance(value, int):
        found = Decimal(value)
    elif isinstance(value, str):
        try:
            found = Decimal(value.strip())
        except ArithmeticError:
            return None
    else:
        return None
    return found if found.is_finite() else None


def scaled(value, factor: int) -> int | None:
    """``value`` x ``factor`` as a whole number, half away from zero; None if it is no number."""
    found = _decimal(value)
    if found is None:
        return None
    return int((found * factor).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def paise(value) -> int | None:
    return scaled(value, 100)


def qty_u(value) -> int | None:
    return scaled(value, QTY_SCALE)


def price_u(value) -> int | None:
    return scaled(value, PRICE_SCALE)


def pct(value) -> str | None:
    found = _decimal(value)
    if found is None:
        return None
    return format(found.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), "f")


def _need(value: int | None, what: str) -> int:
    if value is None:
        raise Unreadable(what)
    return value


def _text(value) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


# ---- the parts ------------------------------------------------------------------------------
def parse_holding(item: Mapping[str, Any]) -> dict[str, Any]:
    key = _text(item.get("instrument_token"))
    if key is None:
        raise Unreadable("instrument_token")
    close = price_u(item.get("close_price"))
    return {
        "instrument_key": key,
        "exchange": None,
        "symbol": None,
        "name": _text(item.get("company_name")) or _text(item.get("trading_symbol")) or key,
        "isin": _text(item.get("isin")),
        "qty_u": _need(qty_u(item.get("quantity")), "quantity"),
        "t1_qty_u": qty_u(item.get("t1_quantity")) or 0,
        # 0 is no buying price: Upstox sends null (or 0) for shares received, not bought (an IPO
        # allotment, a bonus, a transfer), and one such row must not lose the whole holdings read
        # (OpenAlgo #2642 met the same in its totals). The screen leaves it out of cost and P&L.
        "avg_price_u": price_u(item.get("average_price")) or 0,
        "last_price_u": _need(price_u(item.get("last_price")), "last_price"),
        "close_price_u": close or None,
        "pnl_paise": paise(item.get("pnl")) or 0,
        "product": _text(item.get("product")) or "D",
        "collateral_qty_u": qty_u(item.get("collateral_quantity")) or 0,
        "collateral_type": _text(item.get("collateral_type")),
        "haircut_pct": pct(item.get("haircut")),
        "cnc_used_qty_u": qty_u(item.get("cnc_used_quantity")) or 0,
    }


#: A mutual fund's ISIN, alone or after an exchange word and a ``|``.
_FUND_ISIN = re.compile(r"(?:[^|]*\|)?(IN[A-Z0-9]{10})")


def day_of_text(value: Any) -> int | None:
    """``2026-03-06`` (or a time after it) as the day 20260306; None if it is not a date."""
    try:
        return int(date.fromisoformat(str(value or "").strip()[:10]).strftime("%Y%m%d"))
    except ValueError:
        return None


def parse_mutual_fund(item: Mapping[str, Any]) -> dict[str, Any]:
    """One row of ``GET /v2/mf/holdings`` (D27): the units of one fund in one folio, at the latest
    NAV Upstox has, with that NAV's own day. What Upstox does not say is None, never 0: no buying
    price, no NAV, no P&L. The ISIN is Upstox's ``instrument_key`` when it gives one. The folio
    is an account number: the owner's page alone is given it (``upstox_ops``)."""
    found = _FUND_ISIN.fullmatch((_text(item.get("instrument_key")) or "").upper())
    isin, name = found and found[1], _text(item.get("fund"))
    if name is None and isin is None:
        raise Unreadable("fund")
    return {
        "isin": isin,
        "name": name or isin,
        "folio": _text(item.get("folio")),
        "qty_u": _need(qty_u(item.get("quantity")), "quantity"),
        "avg_price_u": price_u(item.get("average_price")) or None,
        "last_price_u": price_u(item.get("last_price")) or None,
        "nav_day": day_of_text(item.get("last_price_date")),
        "pnl_paise": paise(item.get("pnl")),
        "pledged_qty_u": qty_u(item.get("pledged_quantity")) or None,
    }


def held_qty_u(row: Mapping[str, Any]) -> int:
    """The units of a holding that are counted as held, for a row as read or a line of a closing
    record: Upstox's ``quantity``. Shares still arriving (``t1_quantity``) stand beside it on the
    card and are in no value. The one rule of the Upstox tab's Holdings and Allocation (the phone's
    ``holdingNow``), of the closing record's value and of net worth."""
    return row["qty_u"] if "qty_u" in row else row["qty"]


def side_of(qty: int, key: str = "", product: str = "") -> str:
    """Which way a position faces, from its quantity's sign: long, short or closed; ``sold`` for
    delivery shares (NSE, BSE) below zero, which were sold out of the holdings and are no short
    (E61). A family member is shown it whatever the mask hides (M2.8): the floor removes the
    quantity, never this word, so the direction no longer goes with it."""
    if qty < 0 and product == "D" and key.startswith(("NSE_EQ|", "BSE_EQ|")):
        return "sold"
    return "long" if qty > 0 else "short" if qty < 0 else "closed"


def parse_position(item: Mapping[str, Any]) -> dict[str, Any]:
    key = _text(item.get("instrument_token"))
    if key is None:
        raise Unreadable("instrument_token")
    close = price_u(item.get("close_price"))
    multiplier = _decimal(item.get("multiplier"))
    qty = _need(qty_u(item.get("quantity")), "quantity")
    product = _text(item.get("product")) or ""
    return {
        "instrument_key": key,
        "exchange": None,
        "symbol": None,
        "name": _text(item.get("trading_symbol")) or key,
        "product": product,
        "side": side_of(qty, key, product),
        "qty_u": qty,
        "overnight_qty_u": qty_u(item.get("overnight_quantity")) or 0,
        "day_buy_qty_u": qty_u(item.get("day_buy_quantity")) or 0,
        "day_sell_qty_u": qty_u(item.get("day_sell_quantity")) or 0,
        "avg_price_u": price_u(item.get("average_price")) or 0,
        "buy_price_u": price_u(item.get("buy_price")) or 0,
        "sell_price_u": price_u(item.get("sell_price")) or 0,
        "last_price_u": _need(price_u(item.get("last_price")), "last_price"),
        "close_price_u": close or None,
        "multiplier": 1
        if multiplier is None
        else (
            int(multiplier) if multiplier == multiplier.to_integral_value() else float(multiplier)
        ),
        "pnl_paise": paise(item.get("pnl")) or 0,
        "realised_paise": paise(item.get("realised")) or 0,
        "unrealised_paise": paise(item.get("unrealised")) or 0,
        "value_paise": paise(item.get("value")) or 0,
    }


def instant(value) -> int | None:
    """Upstox's ``YYYY-MM-DD HH:MM:SS`` (IST) as epoch milliseconds; None if it is not one."""
    if not isinstance(value, str):
        return None
    text = value.strip().replace("T", " ")[:19]
    try:
        stamp = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    days = (stamp.date() - date(1970, 1, 1)).days
    seconds = stamp.hour * 3600 + stamp.minute * 60 + stamp.second
    return days * MS_PER_DAY + seconds * 1000 - IST_OFFSET_MS


def _upper(value) -> str | None:
    text = _text(value)
    return text.upper() if text else None


def parse_order(item: Mapping[str, Any]) -> dict[str, Any]:
    """One row of ``GET /v2/order/retrieve-all``. Prices are ``price_u``, quantities ``qty_u``,
    times epoch milliseconds. ``placed_by`` (the account's own id) and ``guid`` are not kept."""
    order_id, key = _text(item.get("order_id")), _text(item.get("instrument_token"))
    if order_id is None:
        raise Unreadable("order_id")
    if key is None:
        raise Unreadable("instrument_token")
    side = _upper(item.get("transaction_type"))
    if side not in ("BUY", "SELL"):
        raise Unreadable("transaction_type")
    return {
        "order_id": order_id,
        "exchange_order_id": _text(item.get("exchange_order_id")),
        "parent_order_id": _text(item.get("parent_order_id")),
        "instrument_key": key,
        "exchange": _upper(item.get("exchange")),
        "symbol": _text(item.get("trading_symbol")),
        "product": _text(item.get("product")) or "",
        "order_type": _upper(item.get("order_type")),
        "validity": _upper(item.get("validity")),
        "variety": _upper(item.get("variety")),
        "transaction_type": side,
        "status": _text(item.get("status")) or "",
        "status_message": _text(item.get("status_message")),
        "is_amo": item.get("is_amo") is True,
        "tag": _text(item.get("tag")),
        "qty_u": _need(qty_u(item.get("quantity")), "quantity"),
        "filled_qty_u": qty_u(item.get("filled_quantity")),
        "pending_qty_u": qty_u(item.get("pending_quantity")),
        "disclosed_qty_u": qty_u(item.get("disclosed_quantity")),
        "price_u": price_u(item.get("price")),
        "trigger_price_u": price_u(item.get("trigger_price")),
        "avg_price_u": price_u(item.get("average_price")),
        "placed_at": instant(item.get("order_timestamp")),
        "exchange_at": instant(item.get("exchange_timestamp")),
    }


def parse_trade(item: Mapping[str, Any]) -> dict[str, Any]:
    """One row of ``GET /v2/order/trades/get-trades-for-day``: one execution. The amount is
    quantity x average price in paise, worked out in ``Decimal``."""
    trade_id, order_id = _text(item.get("trade_id")), _text(item.get("order_id"))
    if trade_id is None:
        raise Unreadable("trade_id")
    if order_id is None:
        raise Unreadable("order_id")
    key = _text(item.get("instrument_token"))
    if key is None:
        raise Unreadable("instrument_token")
    side = _upper(item.get("transaction_type"))
    if side not in ("BUY", "SELL"):
        raise Unreadable("transaction_type")
    quantity, average = _decimal(item.get("quantity")), _decimal(item.get("average_price"))
    if quantity is None or average is None:
        raise Unreadable("quantity")
    return {
        "trade_id": trade_id,
        "order_id": order_id,
        "exchange_order_id": _text(item.get("exchange_order_id")),
        "instrument_key": key,
        "exchange": _upper(item.get("exchange")),
        "symbol": _text(item.get("trading_symbol")),
        "product": _text(item.get("product")) or "",
        "order_type": _upper(item.get("order_type")),
        "transaction_type": side,
        "qty_u": _need(qty_u(quantity), "quantity"),
        "price_u": _need(price_u(average), "average_price"),
        "amount_paise": _need(paise(quantity * average), "amount"),
        "placed_at": instant(item.get("order_timestamp")),
        "exchange_at": instant(item.get("exchange_timestamp")),
    }


GROUP_LABELS = {
    "cash_available_to_trade": "Cash available to trade",
    "pledge_available_to_trade": "Available against pledged holdings",
    "cash_unavailable_to_trade": "Cash not available yet",
    "pledge_unavailable_to_trade": "Pledged holdings not available",
}
LINE_LABELS = {
    "cash.opening_balance": "Opening balance",
    "cash.added_today": "Added today",
    "cash.withdrawn_today": "Withdrawn today",
    "cash.amount_from_stock_sale": "From stock sales",
    "cash.unpaid_charges": "Unpaid charges",
    "margin_used.total": "Margin used",
    "margin_used.mtf": "Margin used for MTF",
    "margin_used.loss.total": "Losses counted as margin",
    "margin_used.loss.realised": "Realised losses",
    "margin_used.loss.unrealised": "Unrealised losses",
    "margin_used.span_exposure": "SPAN and exposure margin",
    "margin_used.cash_margin_var_elm": "VaR and extreme loss margin",
    "margin_used.premium_present": "Option premium",
    "margin_used.delivery_margin.total": "Delivery margin",
    "margin_used.delivery_margin.equity": "Delivery margin, equity",
    "margin_used.delivery_margin.fo_settlement": "Delivery margin, F&O settlement",
    "margin_from_pledge.total": "Margin from pledged holdings",
    "margin_from_pledge.equity": "From pledged shares",
    "margin_from_pledge.mutual_funds": "From pledged mutual funds",
    "unsettled_profit.todays_profit": "Unsettled profit, today",
    "unsettled_profit.previous_days": "Unsettled profit, earlier days",
    "equity": "Pledged shares",
    "mutual_funds": "Pledged mutual funds",
}


def _label(path: str) -> str:
    return LINE_LABELS.get(path) or path.replace("_", " ").replace(".", ": ").capitalize()


def _lines(node: Mapping[str, Any], prefix: str = "") -> list[dict[str, Any]]:
    out = []
    for name, value in node.items():
        path = f"{prefix}{name}"
        if isinstance(value, Mapping):
            out.extend(_lines(value, path + "."))
        elif (amount := paise(value)) is not None:
            out.append({"key": path, "label": _label(path), "paise": amount})
    return out


def parse_funds(data: Mapping[str, Any]) -> dict[str, Any]:
    """The V3 tree as groups of labelled lines: every number kept, none invented."""
    available = data.get("available_to_trade")
    if not isinstance(available, Mapping):
        raise Unreadable("available_to_trade")
    total = _need(paise(available.get("total")), "available_to_trade.total")
    groups = []
    for top in data.values():
        if not isinstance(top, Mapping):
            continue
        for name, child in top.items():
            if not isinstance(child, Mapping):
                continue
            lines = [ln for ln in _lines(child) if ln["key"] != "total"]
            groups.append(
                {
                    "key": name,
                    "label": GROUP_LABELS.get(name) or name.replace("_", " ").capitalize(),
                    "total_paise": paise(child.get("total")),
                    "lines": lines,
                }
            )
    return {"available_paise": total, "groups": groups}


ROW_PARSERS = {
    "holdings": parse_holding,
    "positions": parse_position,
    "mtf": parse_position,
    "mutual_funds": parse_mutual_fund,
    "orders": parse_order,
    "trades": parse_trade,
}


def parse_part(name: str, payload: Any) -> Any:
    """The part's figures from the decoded answer; Unreadable if it is not shaped as expected."""
    if not isinstance(payload, Mapping) or payload.get("status") != "success":
        raise Unreadable("status")
    data = payload.get("data")
    if name == "funds":
        if not isinstance(data, Mapping):
            raise Unreadable("data")
        return parse_funds(data)
    if data is None:
        return []
    if not isinstance(data, list):
        raise Unreadable("data")
    parser = ROW_PARSERS[name]
    out, skipped = [], 0
    for item in data:
        try:
            out.append(parser(item) if isinstance(item, Mapping) else _skip())
        except Unreadable:
            skipped += 1
    if skipped:
        log.warning("%d rows of the %s answer were not readable and are left out", skipped, name)
    return out


def _skip():
    raise Unreadable("row")


# ---- time ------------------------------------------------------------------------------------
def minute_of_day(now_ms: int) -> int:
    return (now_ms + IST_OFFSET_MS) % MS_PER_DAY // 60_000


def in_funds_window(now_ms: int) -> bool:
    """True from 00:00 up to, not including, 05:30 IST."""
    return minute_of_day(now_ms) < FUNDS_OPENS_MIN


def at_clock(ms: int) -> str:
    seconds = (ms + IST_OFFSET_MS) % MS_PER_DAY // 1000
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def at_12h(ms: int) -> str:
    minutes = minute_of_day(ms)
    hour, minute = divmod(minutes, 60)
    return f"{(hour + 11) % 12 + 1}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def again_words(at_ms: int | None, now_ms: int) -> str:
    """When a read Upstox refused alone is asked again, as the owner reads it (v0.17.0 review
    M2): "SUDARSHAN asks Upstox again after 08:00 on Tue 24 Nov." The day is always named, so
    the sentence stays true wherever it is kept and read later (a report, the journal's line).
    Empty when nothing but a new token file asks it again."""
    if at_ms is None:
        return ""
    day = day_of_instant(at_ms)
    on = f"{WEEKDAYS[to_date(day).weekday()]} {date_short(day, day_of_instant(now_ms))}"
    return f"SUDARSHAN asks Upstox again after {at_clock(at_ms)[:5]} on {on}."


# ---- the reader ------------------------------------------------------------------------------
@dataclass
class PartMemory:
    data: Any = None
    read_at: int | None = None
    tried_at: int = 0
    state: str = "unavailable"
    note: str | None = None
    #: Why the note says the read was refused (a 401): "token" or "read" (UpstoxReader.stopped);
    #: None for any other note. ``book`` settles a batch's words by it (v0.17.0 review M1).
    refused: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def view(self) -> dict[str, Any]:
        return {"state": self.state, "read_at": self.read_at, "note": self.note, "data": self.data}


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_mtime_ns, stat.st_size


class Pause(NamedTuple):
    """A read Upstox refused alone (verification V1, review M2): the token file's signature then,
    when it may be asked again (epoch ms; None: only a new token file asks it), whether it has
    been asked again since (a refusal of that try is a real one: once a day from then), and
    whether Upstox accepted the token at a holdings or positions read since it was refused (v0.18.0
    verification V2: only then do its words say the rest is not affected)."""

    sig: tuple[int, int] | None
    due: int | None
    tried: bool = False
    alone: bool = False


class UpstoxReader:
    def __init__(
        self,
        token_file: Path,
        base_url: str,
        *,
        clock: Callable[[], int],
        budget: Budget | None = None,
        client: httpx.AsyncClient | None = None,
        decorate: Callable[[list[dict[str, Any]], int], None] | None = None,
        calendar: Any = None,
    ):
        self.token_file, self.base_url = Path(token_file), base_url.rstrip("/")
        self.clock, self.budget = clock, budget or Budget()
        #: The exchange's calendar, for when a read refused alone is asked again (the service's;
        #: without one, every weekday trades).
        self.calendar = calendar
        self._client, self._own_client = client, client is None
        #: Fills exchange, symbol and the auction fields of rows (set by the service).
        self.decorate = decorate
        self._memory = {name: PartMemory() for name in UPSTOX_PARTS}
        #: The token file's signature when Upstox refused a read in JUDGES (401): while the file
        #: is that one, every read pauses, here and in the report reader.
        self._confirmed_at: tuple[int, int] | None = None
        #: While that holds: when Upstox last refused such a read, or a holdings read was last
        #: asked again (``ask_again``, verification V2); the next try is counted from it.
        self._paused_since: int | None = None
        #: Each other read Upstox refused, by the budget's name of its API (verification V1): only
        #: that read pauses, until it is asked again (review M2) or the token file changes.
        self._paused: dict[str, Pause] = {}
        #: The token file's signature and the time of the last read in JUDGES Upstox answered (200):
        #: what a 401 on another read is judged by (``judge``, v0.18.0 verification V2).
        self._accepted: tuple[tuple[int, int] | None, int] | None = None
        self._told: set[str] = set()
        #: Told of each read in JUDGES that Upstox answered: ("ok" or "failed", the time, the
        #: token file's signature before the read). Set by the service (probe.heard).
        self.on_verdict: Callable[[str, int, tuple[int, int] | None], None] | None = None

    # ---- the client ------------------------------------------------------------------------
    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False)
        return self._client

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None and self._own_client:
            await client.aclose()

    def kept(self, name: str) -> dict[str, Any] | None:
        """A part as last read or tried, asking Upstox nothing; None when it was never asked."""
        memory = self._memory[name]
        return memory.view() if memory.tried_at else None

    def held_keys(self) -> list[str]:
        """The instrument keys of the holdings last read (for the feed claims)."""
        rows = self._memory["holdings"].data or []
        return [r["instrument_key"] for r in rows]

    # ---- the book --------------------------------------------------------------------------
    async def book(
        self,
        parts: list[str] | tuple[str, ...],
        max_age_s: float | None = None,
        principal: str = OWNER,
    ) -> dict[str, dict[str, Any]]:
        """The parts asked for. ``principal`` is whose read it is: anyone but the owner spends
        from the budget only above the owner's reserve (budget.RESERVE), and a read the budget
        refuses (the reserve, or a bucket empty for the owner too) answers the figures already
        held and changes nothing in the memory the owner reads from."""
        age = MAX_AGE_S if max_age_s is None else max_age_s
        names = [n for n in UPSTOX_PARTS if n in parts]
        views = await asyncio.gather(*(self._part(name, age, principal) for name in names))
        return self._one_voice(dict(zip(names, views, strict=True)))

    def _one_voice(self, views: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """A batch's words, chosen once all its answers are in (v0.17.0 review M1): the parts are
        read at once, so MTF's or funds' 401 can land before the holdings or positions 401 that
        says Upstox refuses the token. While it refuses this very token file, a part that says
        its read alone was refused was refused with the token: it says the token's words too and
        keeps no pause of its own, so one refresh never says both."""
        sig = _signature(self.token_file)
        if self._confirmed_at is None or self._confirmed_at != sig:
            return views
        for name, view in views.items():
            memory = self._memory[name]
            if memory.refused == "read" and view["note"] == memory.note:
                self._paused.pop(API_OF.get(name, name), None)
                self._fail(memory, memory.tried_at, WORDS["token_refused"], refused="token")
                views[name] = memory.view()
        return views

    async def _part(self, name: str, age_s: float, principal: str = OWNER) -> dict[str, Any]:
        memory = self._memory[name]
        if self._fresh(memory, self.clock(), age_s):
            return memory.view()
        held = False
        async with memory.lock:  # single flight: the second caller finds the first one's answer
            if not self._fresh(memory, self.clock(), age_s):
                held = await self._read(name, memory, principal) == "held"
        return self._held_back(memory) if held else memory.view()

    async def ask_again(self) -> dict[str, Any]:
        """One holdings read while Upstox refuses the token itself (verification V2), through the
        budget and the 429 pause like any read, single flight with the tab's: Upstox's answer
        ends the pause (200) or holds it (401). The token check job asks for it when it is due
        (``probe.retry_step``); every other read stays paused meanwhile."""
        memory = self._memory["holdings"]
        async with memory.lock:
            await self._read("holdings", memory, retry=True)
        return memory.view()

    async def judge(
        self, api: str, sig: tuple[int, int] | None, sent_at: int, principal: str = OWNER
    ) -> str:
        """A read of ``api`` sent at ``sent_at`` that Upstox refused (401) and ``refused`` paused
        alone: whether it was refused alone, settled before its words are chosen (v0.18.0
        verification V2), since Upstox may be refusing the token itself, first met on this read.
        A holdings or positions read of this token file answered since then (one in flight is
        waited for) settles it with no call; else one holdings read goes, single flight with the
        tab's and through the budget. A verdict found before this read was sent never settles it:
        a try refused again may be the token stopping since (v0.18.0, two faults in a row).
        "token" when Upstox refuses the token (the read keeps no pause of its own, and the token
        line fails), else "read": its pause is alone when Upstox accepted the token, and unsure
        when that read could not tell (a fault, a 429 pause, an empty bucket)."""
        if self.told(sig, sent_at) is None:
            for name in JUDGES:  # a read the same refresh has in flight answers first
                async with self._memory[name].lock:
                    pass
            memory = self._memory["holdings"]
            async with memory.lock:
                if self.told(sig, sent_at) is None:
                    await self._read("holdings", memory, principal)
        told = self.told(sig, sent_at)
        if told == "token":
            self._paused.pop(api, None)  # that refusal (review M1)
            return "token"
        pause = self._paused.get(api)
        if pause is not None and pause.sig == sig:
            self._paused[api] = pause._replace(alone=told == "accepted")
        return "read"

    def _accepted_since(self, sig: tuple[int, int] | None, sent_at: int) -> bool:
        """Upstox answered a read in JUDGES of the token file ``sig`` since ``sent_at``, or within
        the five seconds before it that a read is fresh for."""
        accepted = self._accepted
        return accepted is not None and accepted[0] == sig and accepted[1] >= sent_at - MAX_AGE_MS

    def told(self, sig: tuple[int, int] | None, sent_at: int) -> str | None:
        """What Upstox has said of the token file ``sig`` for a read sent at ``sent_at``, with no
        call: "token" while it refuses that file at holdings or positions, "accepted" when it
        answered a read in JUDGES of it since (``_accepted_since``), None when nothing has told
        yet. The corporate actions' 401 is worded by it too (v0.18.0)."""
        if self._confirmed_at is not None and self._confirmed_at == sig:
            return "token"
        return "accepted" if self._accepted_since(sig, sent_at) else None

    def _accept(self, sig: tuple[int, int] | None, now: int) -> None:
        """Upstox answered a read in JUDGES sent with the token file ``sig``: it accepts the token
        as of ``now``, so each read it refused alone with that file was refused alone."""
        self._accepted = (sig, now)
        for api, pause in list(self._paused.items()):
            if pause.sig == sig and not pause.alone:
                self._paused[api] = pause._replace(alone=True)

    def alone(self, api: str) -> bool:
        """Whether the read of ``api`` that pauses alone is known to be refused alone (V2): its
        words then say the rest is not affected; otherwise they say nothing about the rest."""
        pause = self._paused.get(api)
        return pause is not None and pause.alone and pause.sig == _signature(self.token_file)

    def paused_since(self) -> int | None:
        """While Upstox refuses the token itself: when it last refused a holdings or positions
        read or a holdings read was last asked again. None while it does not."""
        if self.stopped("holdings", _signature(self.token_file)) != "token":
            return None
        return self._paused_since

    @staticmethod
    def _held_back(memory: PartMemory) -> dict[str, Any]:
        """The figures held, said to be old, for a read the owner's reserve refused: the shared
        memory is left as it was, so the owner's next read is not told it failed."""
        if memory.data is not None and memory.read_at is not None:
            note = f"{WORDS['held_back']} Figures from {at_clock(memory.read_at)}. They refresh in a minute."
            return {"state": "stale", "read_at": memory.read_at, "note": note, "data": memory.data}
        return {
            "state": "unavailable",
            "read_at": None,
            "note": f"{WORDS['held_back']} They refresh in a minute.",
            "data": None,
        }

    @staticmethod
    def _fresh(memory: PartMemory, now: int, age_s: float) -> bool:
        if memory.state == "ok" and memory.read_at is not None:
            return now - memory.read_at < age_s * 1000
        return memory.tried_at != 0 and now - memory.tried_at <= FAILED_REUSE_MS

    # ---- one read --------------------------------------------------------------------------
    def _say_once(self, key: str, text: str, *args: Any) -> None:
        if key not in self._told:
            self._told.add(key)
            log.warning(text, *args)

    def _fail(
        self,
        memory: PartMemory,
        now: int,
        words: str,
        *,
        figures: str = "",
        refused: str | None = None,
    ) -> None:
        """Keep the last good figures and say why they are not fresh (``refused``: a 401's)."""
        memory.tried_at, memory.refused = now, refused
        if memory.data is not None and memory.read_at is not None:
            memory.state = "stale"
            memory.note = f"{words} Figures from {at_clock(memory.read_at)}.{figures}".strip()
        else:
            memory.state, memory.note = "unavailable", f"{words}{figures}".strip()

    def _token(self) -> str | None:
        try:
            token = self.token_file.read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeDecodeError):
            return None
        return token if len(token) >= TOKEN_MIN and not any(c.isspace() for c in token) else None

    # ---- the pauses a 401 sets (verification V1) -------------------------------------------
    def stopped(self, api: str, sig: tuple[int, int] | None) -> str | None:
        """Why a read of ``api`` (the budget's name) with the token file ``sig`` is not sent:
        ``"token"`` while Upstox refuses the token itself (every read pauses), ``"read"`` while
        it refuses this read alone and its time to be asked again has not come (review M2),
        None when it may go. A changed file is asked again."""
        if self._confirmed_at is not None and self._confirmed_at != sig:
            self._confirmed_at = self._paused_since = None
            self._told.discard("401")
        for name in [n for n, pause in self._paused.items() if pause.sig != sig]:
            del self._paused[name]
            self._told.discard(f"401 {name}")
        if self._confirmed_at is not None:
            return "token"
        pause = self._paused.get(api)
        return "read" if pause is not None and not self._due(pause) else None

    def _due(self, pause: Pause) -> bool:
        return pause.due is not None and self.clock() >= pause.due

    def _again_at(self, now: int, *, daily: bool) -> int | None:
        """When a read refused alone at ``now`` is asked again (review M2): the token's own retry
        time (``probe.next_try``: 15 minutes later in market hours, else a trading day's 08:00 or
        15:45 or the next session), or, once a try of it was refused too, the next trading day's
        08:00 (``probe.next_daily_try``): one call a day while the refusal is real."""
        from . import probe  # probe imports this module

        calendar = probe.Weekdays() if self.calendar is None else self.calendar
        return (probe.next_daily_try if daily else probe.next_try)(calendar, now)

    def sending(self, api: str, sig: tuple[int, int] | None) -> bool:
        """Called right before a read of ``api`` is sent: False when it pauses alone and its time
        has not come (another read took the try meanwhile), so it is not sent. A read whose time
        has come is that try: the next waits for the next try time whatever Upstox answers, so a
        fault answer never makes a storm (review M2)."""
        pause = self._paused.get(api)
        if pause is None or pause.sig != sig:
            return True
        if not self._due(pause):
            return False
        self._paused[api] = pause._replace(
            due=self._again_at(self.clock(), daily=False), tried=True
        )
        return True

    def answered(self, api: str, sig: tuple[int, int] | None) -> None:
        """Upstox answered a read of ``api`` sent with the token file ``sig`` (200): a pause of
        that read alone ends, so a refusal that was a passing fault clears itself (review M2)."""
        pause = self._paused.get(api)
        if pause is not None and pause.sig == sig:
            del self._paused[api]
            self._told.discard(f"401 {api}")
            log.info("Upstox answered the %s read again; it is read as usual.", api)

    def again_at(self, apis: tuple[str, ...]) -> int | None:
        """When a read of ``apis`` that pauses alone is asked again (the latest of them); None
        when none pauses alone, or nothing but a new token file asks one again."""
        sig = _signature(self.token_file)
        dues = [
            pause.due for api, pause in self._paused.items() if api in apis and pause.sig == sig
        ]
        return None if not dues or None in dues else max(dues)

    def refused(self, api: str, sig: tuple[int, int] | None) -> str:
        """Upstox answered 401 to a read of ``api`` sent with the token file ``sig``: a read in
        JUDGES pauses every read (``"token"``), any other read pauses itself (``"read"``), unless
        Upstox already refuses that very token file at holdings or positions: then this 401 is
        that refusal, landed after it, and the read keeps no pause of its own (review M1). A read
        refused alone is asked again at the token's retry time; once that try is refused too, at
        the next trading day's 08:00 (review M2)."""
        if api in JUDGES:
            self._confirmed_at, self._paused_since = sig, self.clock()
            self._say_once(
                "401", "Upstox refused the read-only token at a holdings or positions read; "
                "every read pauses until the token file changes."
            )  # fmt: skip
            return "token"
        if self._confirmed_at is not None and self._confirmed_at == sig:
            self._paused.pop(api, None)
            return "token"
        now, pause = self.clock(), self._paused.get(api)
        if pause is None or pause.sig != sig:
            self._paused[api] = Pause(sig, self._again_at(now, daily=False))
        elif pause.tried:  # it was asked again and refused again: a real refusal
            # Whether alone is judged afresh (v0.18.0, two faults in a row): the token may have
            # stopped since the verdict found before this try was sent.
            self._paused[api] = pause._replace(due=self._again_at(now, daily=True), alone=False)
            log.warning("Upstox refused the %s read again. %s", api, self._again(api, now))
        # else a read sent before the first refusal landed: that pause stands as it is
        self._say_once(
            f"401 {api}", "Upstox refused the read-only token for its %s read; that read alone "
            "pauses. %s", api, self._again(api, now),
        )  # fmt: skip
        return "read"

    def _again(self, api: str, now: int) -> str:
        return again_words(self.again_at((api,)), now)

    def _refusal(self, name: str, why: str) -> str:
        if why == "token":
            return WORDS["token_refused"]
        api = API_OF.get(name, name)
        key = f"not_allowed_{name}" if self.alone(api) else f"unsure_{name}"  # V2
        return f"{WORDS[key]} {self._again(api, self.clock())}".strip()

    async def _read(
        self, name: str, memory: PartMemory, principal: str = OWNER, *, retry: bool = False
    ) -> str | None:
        """One read into ``memory``; ``"held"`` when the owner's reserve refused it. ``retry``:
        the holdings read ``ask_again`` lets through while Upstox refuses the token itself."""
        now = self.clock()
        sig = _signature(self.token_file)  # the file whose token this read sends
        api = API_OF.get(name, name)
        why = self.stopped(api, sig)
        retry = retry and why == "token" and name == "holdings"
        if why is not None and not retry:
            return self._fail(memory, now, self._refusal(name, why), refused=why)
        if name == "funds" and in_funds_window(now):
            return self._window(memory, now)
        left = self.budget.paused_for(api)
        if left:
            return self._fail(memory, now, WORDS["slow"], figures=" They refresh in a minute.")
        token = self._token()
        if token is None:
            self._say_once("token", "The Upstox token file is missing or unreadable.")
            return self._fail(memory, now, WORDS["token_missing"])
        if not self.budget.take(api, principal):
            if principal != OWNER:
                # The reserve said no, or a bucket the owner shares is empty: either way a read
                # for someone else leaves the owner's memory alone, so a family screen never
                # makes the owner's tab say it is busy (v0.10.0 review M4).
                return "held"
            return self._fail(memory, now, WORDS["busy"], figures=" They refresh in a moment.")
        if retry:
            self._paused_since = now  # this try is spent, whatever Upstox answers
        elif not self.sending(api, sig):
            return self._fail(memory, now, self._refusal(name, "read"), refused="read")
        path, extra = PATHS[name]
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", **extra}
        sent_at = now
        try:
            answer = await self.client.get(self.base_url + path, headers=headers)
        except httpx.HTTPError as exc:
            log.warning("Upstox %s did not answer (%s)", name, type(exc).__name__)
            return self._fail(memory, self.clock(), WORDS["silent"])
        finally:
            del token, headers
        now = self.clock()
        status = answer.status_code
        # V3: a 200 that lands after a refusal of the same token file was sent before it (the
        # tab reads holdings and positions at once), so it never replaces "failed"; a holdings
        # read asked again (``retry``) is newer than the refusal and does.
        refused_now = self._confirmed_at is not None and self._confirmed_at == sig
        late = status == 200 and not retry and refused_now
        if name in JUDGES and status in (200, 401) and not late:
            self._verdict("ok" if status == 200 else "failed", now, sig)
            if status == 200:
                self._accept(sig, now)
        if retry and status == 200:
            self._recover()
        if status == 401:
            why = self.refused(api, sig)
            if why == "read":  # settled before the words are chosen (V2)
                why = await self.judge(api, sig, sent_at, principal)
            return self._fail(memory, now, self._refusal(name, why), refused=why)
        if status == 403 and name == "mutual_funds":  # D27: refused alone, the token not in doubt
            why = self.refused(api, sig)
            if why == "read":
                self._paused[api] = self._paused[api]._replace(alone=True)
            return self._fail(memory, now, self._refusal(name, why), refused=why)
        if status == 423 and name == "funds":
            return self._window(memory, now)
        if status == 429 or self._rate_coded(answer):
            self.budget.pause(api, PAUSE_S)
            log.warning("Upstox asked for a pause on %s: %d seconds", name, int(PAUSE_S))
            return self._fail(memory, now, WORDS["slow"], figures=" They refresh in a minute.")
        if status >= 500:
            log.warning("Upstox %s answered with a server fault (%d)", name, status)
            return self._fail(memory, now, WORDS["silent"])
        if status != 200:
            log.warning("Upstox %s refused the request (%d)", name, status)
            return self._fail(memory, now, WORDS["refused"])
        self.answered(api, sig)
        try:
            payload = json.loads(answer.text, parse_float=Decimal)
            data = parse_part(name, payload)
        except (ValueError, Unreadable) as exc:
            log.error("the %s answer could not be read: %s", name, type(exc).__name__)
            return self._fail(memory, now, WORDS["unreadable"])
        if self.decorate is not None and name in ("holdings", "positions", "mtf"):
            try:
                await asyncio.get_running_loop().run_in_executor(None, self.decorate, data, now)
            except Exception:  # names and auction times are a convenience; the figures stand
                log.exception("the %s rows could not be matched to the master contract", name)
        memory.data, memory.read_at, memory.tried_at = data, now, now
        memory.state, memory.note, memory.refused = "ok", None, None

    def _recover(self) -> None:
        """A holdings read asked again while the token was refused was answered: Upstox accepts
        it again, so every pause ends, the reads it refused alone included (each is asked once
        more and pauses again if it is refused again)."""
        self._confirmed_at = self._paused_since = None
        self._paused.clear()
        self._told = {key for key in self._told if not key.startswith("401")}
        log.warning("Upstox accepts the read-only token again; the paused reads resume.")

    def _verdict(self, state: str, now: int, sig: tuple[int, int] | None) -> None:
        """Tell the token check what Upstox said to a read in JUDGES. Never fails a read."""
        if self.on_verdict is not None:
            try:
                self.on_verdict(state, now, sig)
            except Exception:
                log.exception("the token check could not take a read's answer")

    @staticmethod
    def _rate_coded(answer: httpx.Response) -> bool:
        try:
            errors = answer.json().get("errors") or []
        except (ValueError, AttributeError):
            return False
        return any(isinstance(e, dict) and e.get("errorCode") == RATE_CODE for e in errors)

    def _window(self, memory: PartMemory, now: int) -> None:
        memory.tried_at, memory.refused = now, None
        if memory.data is not None and memory.read_at is not None:
            memory.state = "stale"
            memory.note = f"{WORDS['window']} Showing the figures read at {at_12h(memory.read_at)}."
        else:
            memory.state, memory.note = "unavailable", WORDS["window_none"]


def matcher(resolver, prices) -> Callable[[list[dict[str, Any]], int], None]:
    """Fill each row's OpenAlgo symbol and exchange from the master contract and its closing
    auction fields from the price book. Blocking (a database read): run it on a thread."""

    def decorate(rows: list[dict[str, Any]], now: int) -> None:
        found = resolver.by_keys(r["instrument_key"] for r in rows) if resolver else {}
        for row in rows:
            listing = found.get(row["instrument_key"])
            row["exchange"] = listing.exchange if listing else None
            row["symbol"] = listing.symbol if listing else None
            auction = (
                prices.auction_for(row["symbol"], row["exchange"], now)
                if prices is not None and hasattr(prices, "auction_for")
                else (False, None, None, None)
            )
            row["cas"], row["auction_from"], row["auction_until"], row["auction_close"] = auction

    return decorate
