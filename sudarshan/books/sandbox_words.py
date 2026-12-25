"""What the sandbox says when it cannot do what was asked, in a trader's words (v0.25.0).

Analyze mode puts the sandbox's own sentence on the first line of the toast (the ticket's, the
Orders page's and the sandbox's analyzer_update), after "Error:" on Telegram, and in the strategy
module's and Flow's logs. It said "Error placing order: (sqlite3.OperationalError) ...", "Cannot
modify order in complete status", "Order 26121400000012 not found" and "Canceled 3 orders. Failed
to cancel 0 orders.". Each now says the cause and the next action; an exception's words stay in
the log (``logger.exception``), never in an answer.

Only the message text changes. Every field and status code of each answer is as before, and no
reader decides anything on these words: the strategy module, Flow and the scalping terminal pass
the message on as it is, and the cancel-all alerts count the order lists, not the sentence.
"""

from __future__ import annotations

#: An order the sandbox broke on: it may have been saved before it broke (a 500).
ORDER_NOT_CONFIRMED = (
    "This order is not confirmed: it may have gone through. Check Orders before sending it again."
)
#: A change the sandbox broke on.
MODIFY_NOT_CONFIRMED = (
    "This change is not confirmed: it may have gone through. Check the order in Orders before "
    "changing it again."
)
#: A cancel the sandbox broke on.
CANCEL_NOT_CONFIRMED = (
    "This cancel is not confirmed: it may have gone through. Check the order's status before "
    "cancelling it again."
)
#: Cancel all, broken on part way.
CANCEL_ALL_NOT_CONFIRMED = (
    "Cancel all is not confirmed: some cancels may have gone through. Check the orders' status "
    "before cancelling again."
)

#: Why an order that no longer rests was not changed or cancelled, by its status.
_ENDED = {
    ("changed", "complete"): (
        "This order has already filled, so nothing was changed. The fill is in the Trade Book."
    ),
    ("cancelled", "complete"): (
        "This order has already filled, so it was not cancelled. The fill is in the Trade Book."
    ),
    ("changed", "cancelled"): (
        "This order was already cancelled, so nothing was changed. Place a new order if you "
        "still want one."
    ),
    ("cancelled", "cancelled"): "This order was already cancelled.",
    ("changed", "rejected"): (
        "This order was rejected, so nothing was changed. Place a new order if you still want one."
    ),
    ("cancelled", "rejected"): "This order was rejected, so there is nothing to cancel.",
}

_KINDS = {
    "MARKET": "A market order",
    "LIMIT": "A limit order",
    "SL": "A stop-loss limit order",
    "SL-M": "A stop-loss market order",
}


def no_such_order(verb: str) -> str:
    """An order id the sandbox does not have (an order placed in Live mode, say); ``verb`` is
    "changed" or "cancelled". It said "Order <id> not found"."""
    undone = "nothing was changed" if verb == "changed" else "nothing was cancelled"
    return (
        f"The sandbox has no such order, so {undone}. An order placed in Live mode can be "
        f"{verb} only in Live mode."
    )


def ended(verb: str, status: object) -> str:
    """An order that no longer rests, by its status; ``verb`` is "changed" or "cancelled". It
    said "Cannot modify order in complete status"."""
    said = _ENDED.get((verb, str(status or "").strip().lower()))
    if said:
        return said
    undone = "nothing was changed" if verb == "changed" else "it was not cancelled"
    return f"This order is no longer working, so {undone}. Check its status in Orders."


def no_price_to_change(price_type: object, field: str) -> str:
    """A change to a price the order does not have (``field``: "price" or "trigger_price"). It
    said "SL-M orders do not accept a price"."""
    kind = _KINDS.get(str(price_type or "").upper(), "This order")
    what = "limit price" if field == "price" else "trigger price"
    instead = ""
    if kind == _KINDS["SL-M"] and field == "price":
        instead = " Change its trigger price instead."
    elif kind == _KINDS["LIMIT"] and field != "price":
        instead = " Change its limit price instead."
    return f"{kind} has no {what} to change, so nothing was changed.{instead}"


def too_few_shares(symbol: str, quantity: int, available: int) -> str:
    """A Delivery (CNC) sale of more shares than are held and unsold (v0.26.0). It said "Cannot sell
    SBIN in CNC. No positions or holdings available. CNC (delivery) requires existing shares. Use
    MIS for intraday short selling." or "Cannot sell 20 shares of SBIN in CNC. Only 10 shares
    available (Position: 0, Holdings: 10)". Kept in the rejected order's ``rejection_reason`` too."""
    if available <= 0:
        return (
            f"You have no {symbol} left to sell in Delivery (CNC), so nothing was sold. To sell "
            "first and buy back the same day, choose Intraday (MIS)."
        )
    shares = "1 share" if available == 1 else f"{available} shares"
    return (
        f"You have {shares} of {symbol} left to sell in Delivery (CNC), not {quantity}, so nothing "
        f"was sold. Sell {available} or fewer."
    )


#: Cancel all with no order working (it said "No open orders to cancel"), as the Orders page's
#: toast says it (frontend books/sandboxToast.ts, `cancelAllToast`).
NO_WORKING_ORDERS = "No working orders to cancel."

#: Why the sandbox ended an order still working when its session closed, as Upstox ends a day
#: order (sudarshan/books/sandbox_day.py). Kept in the order's ``rejection_reason`` and sent with
#: its ``order_update``; the Orders sheet and the order alert say it (frontend books/orderAlerts.ts).
DAY_ORDER_ENDED = "Ended at the close: a day order does not carry to the next session."


def day_order_ended_overnight(at: str) -> str:
    """Why the sandbox ended, at its session boundary (``at``, "03:00"), an order placed while
    its market was closed: after its exchange's close, or on a day the exchange does not trade.
    It said ``DAY_ORDER_ENDED``, naming a close the order never saw (v0.25.0 review 2, L2). The
    sandbox has no after-market orders and keeps none for the next session, so it says to place
    it again. Kept and read as ``DAY_ORDER_ENDED`` is."""
    return (
        f"Ended at {at}: it was placed while the market was closed, and the sandbox does not "
        "keep an order for the next session. Place it again when the market opens."
    )


def _orders(count: int) -> str:
    return f"{count} order{'' if count == 1 else 's'}"


def cancel_all(cancelled: int, failed: int) -> str:
    """What Cancel all did with the orders it found working. It said "Canceled 3 orders. Failed
    to cancel 0 orders."."""
    if failed == 0:
        return f"{_orders(cancelled)} cancelled." if cancelled else "No order was cancelled."
    them = "it" if failed == 1 else "them"
    if cancelled == 0:
        return f"No order was cancelled: {failed} could not be. Check Orders for {them}."
    return (
        f"{_orders(cancelled)} cancelled; {failed} could not be cancelled. Check Orders for {them}."
    )
