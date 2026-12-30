"""A change of a stop that has triggered (E67).

Every page and alert reads such an order as a stop still, also when Upstox lists it as the limit or
market order it became (``mapping/order_data.price_type``). What the owner then changes is that
order: asked for as a stop anew, its trigger lies behind the price and Upstox refuses the change,
just when he moves the limit after a price that ran past it.
"""

from __future__ import annotations

import json

import pytest

from broker.upstox.api import order_api as upstox
from broker.upstox.mapping.order_data import became, transform_order_data

LISTED = {
    "exchange": "NFO", "product": "NRML", "price": 87.1, "quantity": 65, "status": "open",
    "tradingsymbol": "NIFTY05JAN2725900CE", "order_type": "LIMIT", "trigger_price": 88.0,
    "transaction_type": "SELL", "average_price": 0.0, "filled_quantity": 0, "pending_quantity": 65,
    "status_message": "", "order_id": "261231000000088", "order_timestamp": "2026-12-31 10:41:51",
}  # fmt: skip
#: What the page's form sends of it: the order as the app reads it, with a new limit.
CHANGE = {
    "orderid": "261231000000088", "symbol": "NIFTY05JAN2725900CE", "exchange": "NFO",
    "action": "SELL", "product": "NRML", "pricetype": "SL", "quantity": 65, "price": 84.5,
    "trigger_price": 88.0, "disclosed_quantity": 0,
}  # fmt: skip


@pytest.fixture
def sent(monkeypatch):
    """What Upstox was asked to change; it takes every change."""
    asked: list[dict] = []

    def answer(endpoint, auth, method="GET", payload="", **_more):
        assert (endpoint, method) == ("/v3/order/modify", "PUT")
        asked.append(json.loads(payload))
        return {"status": "success", "data": {"order_id": asked[-1]["order_id"]}}

    monkeypatch.setattr(upstox, "get_api_response", answer)
    return asked


def read(**listed) -> str:
    """The order book as the app reads it with this row in it: the row's kind."""
    return transform_order_data([{**LISTED, **listed}])[0]["pricetype"]


@pytest.mark.parametrize(
    ("listed", "reads", "price"), [("LIMIT", "SL", 84.5), ("MARKET", "SL-M", 0)]
)
def test_it_is_changed_as_the_order_it_became(sent, listed, reads, price):
    assert read(order_type=listed) == reads
    body, code = upstox.modify_order({**CHANGE, "pricetype": reads, "price": price}, "token")
    assert code == 200 and body["status"] == "success"
    (asked,) = sent
    assert (asked["order_type"], asked["price"], asked["trigger_price"]) == (listed, price, 0)
    assert asked["quantity"] == 65 and asked["order_id"] == CHANGE["orderid"]


def test_a_stop_that_waits_for_its_trigger_is_changed_as_a_stop(sent):
    assert read(order_type="SL", status="trigger pending") == "SL"
    upstox.modify_order({**CHANGE, "trigger_price": 86.0}, "token")
    assert (sent[0]["order_type"], sent[0]["trigger_price"]) == ("SL", 86.0)


@pytest.mark.parametrize("now", [{"order_type": "SL"}, {"trigger_price": 0.0}])
def test_what_the_book_says_last_counts(sent, now):
    read()
    assert became(LISTED["order_id"]) == "LIMIT"
    read(**now)
    assert became(LISTED["order_id"]) is None
    upstox.modify_order(dict(CHANGE), "token")
    assert sent[0]["order_type"] == "SL"


def test_a_change_to_a_limit_order_is_left_as_it_was_asked(sent):
    read()
    upstox.modify_order({**CHANGE, "pricetype": "LIMIT", "trigger_price": 0}, "token")
    assert (sent[0]["order_type"], sent[0]["price"]) == ("LIMIT", 84.5)


def test_the_risk_gate_judges_the_change_that_is_sent():
    """The gate stands inside: a limit order's price is judged as one, never by an old trigger."""
    read()
    judged: list[dict] = []
    upstox._as_it_became(lambda data, auth: judged.append(data))(dict(CHANGE), "token")
    assert (judged[0]["pricetype"], judged[0]["trigger_price"]) == ("LIMIT", 0)
    gate, inside = upstox.modify_order.__wrapped__, upstox.modify_order.__wrapped__.__wrapped__
    assert gate is not inside and inside.__name__ == "modify_order"
    assert not hasattr(inside, "__wrapped__")
