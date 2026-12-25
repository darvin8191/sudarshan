"""What becomes of an order that waited in the Action Center once the owner approves it (D22, M6.9,
v0.28.0): in words, for the Action Center's own page.

OpenAlgo answers an approval that placed nothing with "Order approved but execution failed", and the
reason in a field no screen shows; and one that placed two of a basket's three orders with "Order
approved and executed successfully". Both leave the owner believing something went that did not. The
page names the mode it is in (``expected_mode``), and for such a request the words are these; any
other caller of the two routes is answered as before, byte for byte (``said`` and ``all_said`` give
None).
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

from sudarshan.books import exit_guard, expected_mode, surface_exits

Answer = tuple[bool, Any, int]

NOT_CONFIRMED = (
    "The order was approved, but it is not confirmed: it may have gone through. Check Orders "
    "before you place it again."
)
NO_LOGIN = (
    "The order was approved, but nothing was sent: the app is not logged in to Upstox. Log in, then "
    "place the order again."
)
_NO_LOGIN_ANSWER = "Authentication failed"  # services/pending_order_execution_service.py

#: Approve all names this many of the orders that did not go as asked; the page lists every one.
NAMED_AT_MOST = 3


def _parts(response: dict[str, Any]) -> list[dict[str, Any]]:
    """The single orders of a basket, a split or an options order, however deep they are kept."""
    found: list[dict[str, Any]] = []
    for part in response.get("results") or []:
        if isinstance(part, dict):
            inner = part.get("split_results")
            found += _parts({"results": inner}) if isinstance(inner, list) else [part]
    return found


def _went(part: dict[str, Any]) -> bool:
    return part.get("status") == "success" and bool(part.get("orderid"))


def _ended(sentence: object) -> str:
    text = str(sentence or "").strip()
    return text if not text or text[-1] in ".!?" else f"{text}."


def outcome(answer: Answer) -> str | None:
    """What there is to say of one approved order: None when all of it went out."""
    ok, response, _status = answer
    body = response if isinstance(response, dict) else {}
    if ok:
        parts = _parts(body)
        missing = [part for part in parts if not _went(part)]
        if not missing:
            return None
        why = _ended(missing[0].get("message") or missing[0].get("error"))
        went = len(parts) - len(missing)
        return f"Approved, but only {went} of its {len(parts)} orders were placed. {why}".strip()
    if body.get("message") == _NO_LOGIN_ANSWER:
        return NO_LOGIN
    if surface_exits.refused(answer):
        return f"The order was approved, but it was not placed. {_ended(body.get('message'))}".strip()
    return NOT_CONFIRMED


def said(answer: Answer) -> str | None:
    """``outcome`` for the app's own page, which names its mode; None for every other caller, and
    when there is nothing to add to OpenAlgo's words."""
    return outcome(answer) if expected_mode.named() else None


def _name(order_data: str) -> str:
    """One waiting order as the page's words name it: its contract, or its underlying."""
    try:
        order = json.loads(order_data)
        symbol = order.get("symbol") or order.get("underlying")
    except (TypeError, ValueError, AttributeError):
        return ""
    return exit_guard.trader_name((str(order.get("exchange") or ""), str(symbol), "")) if symbol else ""


def all_said(orders: Iterable[tuple[str, Answer]]) -> str | None:
    """Approve all, for the app's own page: how many orders went out and why the rest did not, each
    by name. ``orders``: the order as it was kept (its JSON text), and its answer. None when each
    went out whole, and for every other caller."""
    if not expected_mode.named():
        return None
    answered = [(_name(kept), answer, outcome(answer)) for kept, answer in orders]
    told = [(name, sentence) for name, _answer, sentence in answered if sentence]
    if not told:
        return None
    went = sum(1 for _name_, answer, _sentence in answered if answer[0])
    lead = f"{went} of {len(answered)} approved {'order' if len(answered) == 1 else 'orders'} went out."
    lines = [
        sentence if not name or name in sentence else f"{name}: {sentence}"
        for name, sentence in told[:NAMED_AT_MOST]
    ]
    more = len(told) - len(lines)
    if more:
        lines.append(f"{more} more did not go as asked: look at Orders.")
    return " ".join([lead, *lines])
