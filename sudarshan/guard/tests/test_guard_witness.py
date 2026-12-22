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
    reading = witness.first_look(case["rows"], case["orders"], token, product, side)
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
    trades = [{"order_id": "1", "instrument_token": "T", "quantity": 20}]
    assert witness.with_trades([order], trades, "T")[0]["filled_quantity"] == 30
    trades.append({"order_id": "1", "instrument_token": "T", "quantity": 25})
    assert witness.with_trades([order], trades, "T")[0]["filled_quantity"] == 45
    other = {**order, "instrument_token": "U"}
    assert witness.with_trades([other], trades, "T") == [other]  # another instrument's, untouched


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
