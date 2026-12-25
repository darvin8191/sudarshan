"""SUDARSHAN (M6.9): convert a position to another product through Upstox's own call.

Upstox's own documentation page and its official SDKs give the call as
``PUT /v2/portfolio/convert-position`` (singular) with ``instrument_token``, ``old_product``,
``new_product`` ("I" intraday, "D" delivery), ``transaction_type`` and ``quantity`` (confirmed
25 Dec 2026). What is still taken for granted (what ``transaction_type`` names, units and parts,
the answer's shape, the static IP) stands in one function, ``_upstox_conversion``, and nowhere
else; the list is in ``sudarshan/books/LEGS.md``, part 3. An answer that is not the one described
there is never read as done.

The call moves a position between products, so it is treated as an order is: it takes its turn in
the order budget, is sent once and is never sent again, whatever the answer. A 4xx is a refusal,
in Upstox's words. A 5xx, a timeout, a dropped connection or an answer of another shape may have
gone through: "unknown", which the caller settles from the positions themselves.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any, NamedTuple

import httpx

from broker.upstox.api.order_api import UPSTOX_BASE_URL, _extract_error, _refusal_words
from broker.upstox.api.rate_limiter import apply_rate_limit
from utils.broker_backpressure import BrokerBusyError
from utils.httpx_client import get_httpx_client, request_may_have_been_sent
from utils.logging import get_logger

logger = get_logger(__name__)

#: What became of the call. ``DONE`` is Upstox's word for it; the caller still looks.
DONE, REFUSED, UNKNOWN = "done", "refused", "unknown"
#: How long the answer is waited for.
CONVERT_TIMEOUT_S = 30.0


class _Conversion(NamedTuple):
    method: str
    url: str
    body: dict[str, Any]
    is_done: Callable[[Any], bool]


def _upstox_conversion(token: str, held_as: str, wanted: str, side: str, quantity: int):
    """The whole of what is assumed about the call. The method, the address, the field names and
    the product letters are the documentation's own. NOT CONFIRMED FROM UPSTOX'S DOCUMENTATION:
    which side ``transaction_type`` names, that the quantity is units and may be a part, and the
    answer's shape (``is_done``).

    Args:
        token: The instrument's key, as an order names it.
        held_as, wanted: Upstox's product letters, now and after ("I" intraday, "D" delivery).
        side: "BUY" for a position that was bought (long), "SELL" for one that was sold.
        quantity: Units, as an order's quantity is, never lots.
    """
    return _Conversion(
        method="PUT",
        url=f"{UPSTOX_BASE_URL}/v2/portfolio/convert-position",
        body={
            "instrument_token": token,
            "old_product": held_as,
            "new_product": wanted,
            "transaction_type": side,
            "quantity": quantity,
        },
        is_done=lambda answer: (
            answer.get("status") == "success"
            and isinstance(answer.get("data"), dict)
            and answer["data"].get("status") == "complete"
        ),
    )


def convert_position(
    token: str, held_as: str, wanted: str, side: str, quantity: int, auth: str
) -> tuple[str, str]:
    """Ask Upstox, once, to convert ``quantity`` of a position to another product.

    Returns:
        ``(outcome, words)``: ``DONE``; ``REFUSED`` with Upstox's reason, or ours when nothing
        was sent; or ``UNKNOWN`` when it may have gone through.
    """
    if not os.getenv("BROKER_API_KEY"):
        logger.error("BROKER_API_KEY not set. Cannot convert a position.")
        return REFUSED, ""
    call = _upstox_conversion(token, held_as, wanted, side, quantity)
    try:
        apply_rate_limit("order")
    except BrokerBusyError as exc:  # refused by the pacer before anything was sent (gthread)
        return REFUSED, str(exc)
    try:
        response = get_httpx_client().request(
            call.method,
            call.url,
            headers={
                "Authorization": f"Bearer {auth}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            content=json.dumps(call.body),
            timeout=CONVERT_TIMEOUT_S,
        )
    except httpx.HTTPError as exc:
        logger.exception("No answer came for a position's conversion")
        if isinstance(exc, httpx.TransportError) and not request_may_have_been_sent(exc):
            return REFUSED, "Upstox could not be reached just now"
        return UNKNOWN, ""  # it may have reached Upstox
    status = response.status_code
    if 400 <= status < 500:
        error = _extract_error(response)
        logger.warning(f"Upstox refused a position's conversion ({status}): {error.get('message')}")
        return REFUSED, _refusal_words(error)
    try:
        answer = response.json()
    except ValueError:
        answer = None
    if status < 300 and isinstance(answer, dict) and call.is_done(answer):
        return DONE, ""
    logger.error(f"Upstox's answer to a conversion is not the one expected ({status}): {answer}")
    return UNKNOWN, ""
