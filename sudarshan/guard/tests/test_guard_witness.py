"""What is held behind an order, from Upstox's three lists: every case of README.md's table (M5.13).

witness_vectors.json carries raw rows in the shape Upstox documents and what witness.py must make
of them. test_guard_second_witness.py sends the same cases through the gate.
"""

from __future__ import annotations

import ast
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from sudarshan.guard import rules, witness
from sudarshan.guard.store import IST

HERE = Path(__file__).resolve().parent
GOLDEN = json.loads((HERE / "witness_vectors.json").read_text(encoding="utf-8"))
CASES = GOLDEN["cases"]
NOW = datetime.strptime(GOLDEN["now"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST).timestamp()
TOKENS = {
    "NIFTY27OCT2625900CE": "NSE_FO|49213",
    "NIFTY27OCT2625900PE": "NSE_FO|49214",
    "RELIANCE": "NSE_EQ|R",
}


def _read(case: dict) -> tuple[witness.Reading, bool]:
    """The reading as the gate takes it, and whether the trade list was asked."""
    order = case["order"]
    token, side = TOKENS[order["symbol"]], rules.side_of(order["action"])
    product = rules.position_product("live", order["product"])
    reading = witness.first_look(case["rows"], case["orders"], token, product, side, NOW)
    if reading.doubt in ("", witness.CONVERTED):
        return reading, False  # settled, or nothing the trade list could settle
    again = witness.second_look(
        case["rows"], case["orders"], case["trades"], token, product, side, NOW
    )
    return again, True


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_the_golden_cases(case):
    reading, asked = _read(case)
    order = case["order"]
    held = rules.held_in("live", order["exchange"], order["product"], reading.position)
    assert (held, reading.doubt) == (case["position"], case["doubt"]), case["name"]
    assert asked is case["asks_trades"], case["name"]


def test_every_doubt_and_both_answers_are_covered():
    assert {case["doubt"] for case in CASES} == {"", *witness.DOUBTS}
    assert len({case["id"] for case in CASES}) == len(CASES) >= 40
    assert any(case["sent"] for case in CASES) and any(not case["sent"] for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_a_doubt_never_lets_an_order_go_on_a_position_no_row_shows(case):
    """The rule behind the table: what stays in doubt is closed only as far as a row shows it."""
    reading, _asked = _read(case)
    if reading.doubt:
        token = TOKENS[case["order"]["symbol"]]
        product = rules.position_product("live", case["order"]["product"])
        shown = rules.upstox_position(case["rows"], token, product)
        assert abs(reading.position) <= abs(shown)


@pytest.mark.parametrize(
    ("stamp", "age"),
    [
        ("2026-10-27 10:41:30", 30),
        ("27-Oct-2026 10:41:30", 30),
        ("2026-10-27T10:41:30+05:30", 30),
        ("2026-10-27 10:42:20", -20),  # two clocks that differ a little
        ("2026-10-27 16:11:30", 30),  # India's offset added twice
        ("2026-10-27 09:12:00", 5400),
        ("2026-10-28 09:12:00", None),  # further ahead than either explains
        ("", None),
        ("soon", None),
        (None, None),
    ],
)
def test_when_a_trade_was_made(stamp, age):
    assert witness._age({"exchange_timestamp": stamp}, NOW) == age


def test_what_may_have_been_converted_names_what_the_listed_product_can_close():
    case = next(case for case in CASES if case["id"] == "C1")
    reading, _asked = _read(case)
    assert reading == witness.Reading(0, witness.CONVERTED, {"D": 65})
    bought_back = next(case for case in CASES if case["id"] == "C3")
    assert _read(bought_back)[0].elsewhere == {}  # a buy closes nothing of the NRML long


def test_a_short_that_does_not_add_up_counts_for_what_surely_remains():
    """The mirror of A8 and A12: a converted short bought back a moment ago, then in part."""
    row = {"instrument_token": "T", "product": "D", "quantity": -130, "overnight_quantity": 0,
           "day_buy_quantity": 0, "day_sell_quantity": 130}  # fmt: skip
    sold = {"order_id": "1", "instrument_token": "T", "product": "I", "transaction_type": "SELL",
            "status": "complete", "quantity": 130, "filled_quantity": 130}  # fmt: skip
    bought = {**sold, "order_id": "2", "product": "D", "transaction_type": "BUY",
              "quantity": 65, "filled_quantity": 65, "exchange_timestamp": "2026-10-27 10:41:30"}  # fmt: skip
    seen = witness.second_look([row], [sold, bought], None, "T", "D", rules.BUY, NOW)
    assert seen == witness.Reading(-65, witness.NOT_SIZED)


def test_an_order_with_a_fill_keeps_the_larger_of_the_two_figures():
    order = {"order_id": "1", "instrument_token": "T", "status": "open", "filled_quantity": 30}
    trades = [{"order_id": "1", "trade_id": "a", "instrument_token": "T", "quantity": 20}]
    assert witness.with_trades([order], trades, "T")[0]["filled_quantity"] == 30
    trades.append({"order_id": "1", "trade_id": "b", "instrument_token": "T", "quantity": 25})
    assert witness.with_trades([order], trades, "T")[0]["filled_quantity"] == 45
    # a second trade with no trade id may be the first listed twice: the order's own figure stands
    trades[1] = {"order_id": "1", "instrument_token": "T", "quantity": 25}
    assert witness.with_trades([order], trades, "T")[0]["filled_quantity"] == 30
    unfilled = {**order, "filled_quantity": None}
    assert witness.with_trades([unfilled], trades, "T") == [unfilled]  # and stays untold
    other = {**order, "instrument_token": "U"}
    assert witness.with_trades([other], trades, "T") == [other]  # another instrument's, untouched


# -- one order, several trades (review of v0.26.0, finding 1) -------------------------------------


def _trade(order_id, trade_id, side, quantity, product="I", token="T"):
    return {"order_id": order_id, "trade_id": trade_id, "instrument_token": token,
            "product": product, "transaction_type": side, "quantity": quantity,
            "exchange_timestamp": "2026-10-27 10:41:30"}  # fmt: skip


def _long(quantity):
    return {"instrument_token": "T", "product": "I", "quantity": quantity,
            "day_buy_quantity": quantity, "day_sell_quantity": 0}  # fmt: skip


def test_an_order_s_trades_are_added_up_into_one_row():
    """A row a trade kept only the larger trade of an order (``fills.each_once``): a sale of
    100 as 60 and 40 read as 40 still held, and a buy of 75 in three trades as 25."""
    sold = [_trade("B", "t0", "BUY", 100), _trade("X", "t1", "SELL", 60),
            _trade("X", "t2", "SELL", 40)]  # fmt: skip
    told = witness.as_orders(sold)
    assert [(row["order_id"], row["filled_quantity"]) for row in told] == [("B", 100), ("X", 100)]
    seen = witness.second_look([_long(100)], None, sold, "T", "I", rules.SELL, NOW)
    assert seen == witness.Reading(0)
    bought = [_trade("B", f"t{n}", "BUY", 25) for n in range(3)]
    assert witness.second_look([], None, bought, "T", "I", rules.SELL, NOW) == witness.Reading(75)


@pytest.mark.parametrize(
    "second",
    [
        _trade("X", "t2", "SELL", None),  # no quantity
        _trade("X", "t2", "SELL", "many"),
        _trade("X", "", "SELL", 40),  # no trade id: it may be t1 listed again
        _trade("X", "t2", "BUY", 40),  # one order on two sides
        _trade("X", "t2", "SELL", 40, product="D"),  # and in two products
    ],
)
def test_trades_of_one_order_that_cannot_be_added_up_leave_its_fill_untold(second):
    """Never the part that can be read: a row then counts for what surely remains, and a
    position no row shows is not known."""
    trades = [_trade("B", "t0", "BUY", 100), _trade("X", "t1", "SELL", 60), second]
    told = witness.as_orders(trades)
    assert [row["filled_quantity"] for row in told][1:] in ([None], [None, None])
    listed = witness.second_look([_long(100)], None, trades, "T", "I", rules.SELL, NOW)
    assert listed.doubt == witness.NOT_SIZED and 0 <= listed.position <= 40
    unlisted = witness.second_look([], None, trades, "T", "I", rules.SELL, NOW)
    assert unlisted == witness.Reading(0, witness.NOT_SIZED)


def test_trades_with_no_order_id_are_orders_of_their_own():
    trades = [
        _trade("", "t0", "BUY", 25),
        _trade("", "t1", "BUY", 25),
        _trade(None, "t2", "BUY", 15),
    ]
    assert [row["filled_quantity"] for row in witness.as_orders(trades)] == [25, 25, 15]
    assert witness.second_look([], None, trades, "T", "I", rules.SELL, NOW) == witness.Reading(65)


def test_what_was_closed_lately_is_still_each_trade_s_own_time():
    """A12's rule with the order list unread: of one order's two sales the row has taken in the
    one of 20 minutes ago, and the one of a moment ago may not show yet."""
    row = {"instrument_token": "T", "product": "D", "quantity": 90, "day_buy_quantity": 130,
           "day_sell_quantity": 40}  # fmt: skip
    trades = [_trade("B", "t0", "BUY", 130), _trade("X", "t1", "SELL", 40, product="D"),
              _trade("X", "t2", "SELL", 25, product="D")]  # fmt: skip
    trades[1]["exchange_timestamp"] = "2026-10-27 10:22:00"
    seen = witness.second_look([row], None, trades, "T", "D", rules.SELL, NOW)
    assert seen == witness.Reading(65, witness.NOT_SIZED)


def test_a_trade_on_an_order_the_list_does_not_carry_is_never_added():
    """Matched by order id alone: were the two lists ever to name an order differently, a fill
    would be counted twice and an exit of twice the position let through."""
    orders = [{"order_id": "1", "instrument_token": "T", "status": "complete",
               "product": "I", "transaction_type": "BUY", "filled_quantity": 65}]  # fmt: skip
    trades = [{"order_id": "X-1", "instrument_token": "T", "quantity": 65}]
    assert witness.with_trades(orders, trades, "T") == orders


def test_the_readme_s_table_names_every_case_once():
    text = (HERE.parent / "README.md").read_text(encoding="utf-8")
    named = []
    for line in text.splitlines():
        first = line.split("|")[1].strip() if line.startswith("| ") else ""
        named += re.findall(r"\b[ABCE]\d+\b", first)
    # C2 is the row's other half: what the listed product holds can go
    assert sorted([*named, "C2"]) == sorted(case["id"] for case in CASES)


def test_the_module_is_pure():
    tree = ast.parse((HERE.parent / "witness.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in {"now", "today", "utcnow"}, "the clock is an argument"
    assert imported <= {
        "__future__", "collections.abc", "dataclasses", "datetime", "sudarshan.books", None
    }, imported  # fmt: skip
