"""Closing orders against what is held (M5.20): which working orders protect a position, which
add up to more than it, and which were left working after the position they closed was gone.

A stop and a target placed by hand for one position are two separate orders. When one fills, the
other still works, and a SELL stop left on an option that is no longer held opens a short. This
module is the one rule that says so. The phone runs the same rule
(``frontend/src/sudarshan/books/cover.ts``) and both read one vector file
(``sudarshan/books/tests/vectors/cover.json``), so a card and a message cannot disagree.

It performs no I/O and reads no clock: every input is an argument.

Inputs, for ONE instrument:

``held``
    ``{product: signed quantity}`` as ``sudarshan.books.fills.held_by_product`` gives it, or None
    when it could not be worked out. The instrument is judged as one across its products, because
    a conversion (MIS to NRML in the broker's app) moves quantity between rows with no order.

``orders``
    The instrument's working orders, each a mapping with ``id``, ``side`` (BUY or SELL),
    ``remaining`` (quantity less what has filled), ``pricetype`` (LIMIT, SL, SL-M or MARKET),
    ``product`` and ``placed_at`` (a number; only its order against the last fill's matters).
    MARKET orders are left out: they are on their way. An order marked ``holdings`` (a delivery
    sale of shares held from an earlier day, which no positions row backs) is left out too; only
    the caller can know that.

``last_fill``
    The newest fill on the instrument: ``side``, ``at`` (the same clock as ``placed_at``) and,
    when known, ``quantity``; None when nothing has filled today.

The answer names orders by ``id``:

- ``stops`` and ``targets``: working orders on the side that reduces the holding; a stop is an
  SL or SL-M, a target a LIMIT. ``covered_stop`` and ``covered_target`` are their sums.
- ``excess_stop`` and ``excess_target``: how far each sum is above the quantity held.
- ``leftover``: when nothing is held, or the last fill took the holding through zero, every
  working order on the last fill's side placed before that fill. One placed after it is a new
  idea (a breakout entry) and is never named. ``effect`` says what a leftover would do if it
  filled: ``opens_short``, ``opens_long``, ``adds_short`` or ``adds_long``.
- ``checked`` False (held unknown, or an order row that cannot be read): nothing is named, and
  that is "not checked", never "nothing left".
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

STOP_TYPES = frozenset({"SL", "SL-M"})
TARGET_TYPES = frozenset({"LIMIT"})


def _unchecked() -> dict[str, Any]:
    return {
        "checked": False,
        "held": None,
        "stops": [],
        "targets": [],
        "covered_stop": 0,
        "covered_target": 0,
        "excess_stop": 0,
        "excess_target": 0,
        "leftover": [],
        "effect": None,
    }


def _whole(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    # not a finite number (v0.23.0 server review L2: int(inf) raises): not checked
    if number != number or abs(number) == float("inf") or number != int(number):
        return None
    return int(number)


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


def _word(value: Any) -> str:
    return str(value or "").strip().upper()


def _sign(value: int) -> int:
    return (value > 0) - (value < 0)


CASH_EXCHANGES = frozenset({"NSE", "BSE"})


def sold_from_holdings(exchange: Any, product: Any, quantity: Any) -> bool:
    """Whether a positions row is shares sold out of the holdings (E58): a cash (NSE, BSE) delivery
    quantity below zero. Delivery cannot be sold short, so it is no position: nothing to exit, no
    stop to place, and nothing for Exit all to buy back. The phone's ``soldFromHoldings`` is the
    same."""
    return (
        _word(exchange) in CASH_EXCHANGES
        and _word(product) == "CNC"
        and (_number(quantity) or 0) < 0
    )


def sold_at_upstox(exchange: Any, product: Any, quantity: Any) -> bool:
    """``sold_from_holdings`` for the product an order names (E64). Upstox keeps a share's CNC and
    NRML as one product, its D, so a quantity below zero is shares sold out of the holdings
    whichever of the two the order says. The sandbox keeps them apart: there it is asked as is."""
    word = _word(product)
    return sold_from_holdings(exchange, "CNC" if word == "NRML" else word, quantity)


def held_for_rule(exchange: Any, held: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """What is held, as the rule is asked it (v0.23.0 server review M2). A cash (NSE, BSE)
    delivery quantity below zero is a sale from holdings, not a short position: it counts as 0
    held, so a resting BUY limit is never read as "more than you hold" against it. Every caller
    passes what it holds through here first; the phone's ``heldForRule`` is the same."""
    if held is None or _word(exchange) not in CASH_EXCHANGES:
        return held
    out = dict(held)
    for product, quantity in held.items():
        if sold_from_holdings(exchange, product, quantity):
            out[product] = 0
    return out


def cover(
    held: Mapping[str, Any] | None,
    orders: Iterable[Mapping[str, Any]],
    last_fill: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """What one instrument's working orders mean for what is held of it (see the module's text)."""
    if held is None:
        return _unchecked()
    by_product: dict[str, int] = {}
    for product, quantity in held.items():
        whole = _whole(quantity)
        if whole is None:
            return _unchecked()
        by_product[_word(product)] = whole
    net = sum(by_product.values())

    working: list[tuple[str, int, str, str, float | None]] = []
    for order in orders:
        pricetype = _word(order.get("pricetype"))
        if pricetype == "MARKET" or order.get("holdings") is True:
            continue
        remaining = _whole(order.get("remaining"))
        side = _word(order.get("side"))
        if remaining is None or side not in ("BUY", "SELL"):
            return _unchecked()
        if pricetype not in STOP_TYPES and pricetype not in TARGET_TYPES:
            return _unchecked()
        if remaining <= 0:
            continue
        working.append(
            (
                str(order.get("id") or ""),
                remaining if side == "BUY" else -remaining,
                pricetype,
                _word(order.get("product")),
                _number(order.get("placed_at")),
            )
        )

    out = _unchecked()
    out["checked"] = True
    out["held"] = net
    others: list[tuple[str, int, str, float | None]] = []
    for order_id, signed, pricetype, product, placed_at in working:
        if net != 0 and _sign(signed) == -_sign(net):
            kind = "stop" if pricetype in STOP_TYPES else "target"
            out[f"{kind}s"].append(order_id)
            out[f"covered_{kind}"] += abs(signed)
        else:
            others.append((order_id, signed, product, placed_at))
    for kind in ("stop", "target"):
        out[f"excess_{kind}"] = max(0, out[f"covered_{kind}"] - abs(net))

    if last_fill is None:
        return out
    fill_side = _word(last_fill.get("side"))
    fill_at = _number(last_fill.get("at"))
    if fill_side not in ("BUY", "SELL") or fill_at is None:
        return out
    fill_sign = 1 if fill_side == "BUY" else -1
    if net != 0:
        # Through zero only when the fill is known to have been larger than what it left.
        quantity = _whole(last_fill.get("quantity"))
        if quantity is None or _sign(net) != fill_sign or quantity <= abs(net):
            return out
    for order_id, signed, product, placed_at in others:
        if _sign(signed) != fill_sign or placed_at is None or placed_at >= fill_at:
            continue
        # An order that reduces what its own product still holds is that holding's, not a leftover.
        own = by_product.get(product, 0)
        if own != 0 and _sign(own) == -_sign(signed):
            continue
        out["leftover"].append(order_id)
    if out["leftover"]:
        way = "short" if fill_sign < 0 else "long"
        out["effect"] = f"{'opens' if net == 0 else 'adds'}_{way}"
    return out
