"""Closing orders against what is held (M5.20 N10.1): sudarshan.books.cover on the vector file the
phone's cover.ts reads too (frontend/src/sudarshan/books/cover.test.ts)."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import pytest

from sudarshan.books import cover as rule
from sudarshan.books import fills

FILE = json.loads((Path(__file__).parent / "vectors" / "cover.json").read_text())
VECTORS = FILE["cases"]
CASH_HELD = FILE["cash_held"]
SOLD = FILE["sold_from_holdings"]
BY_NAME = {case["name"]: case for case in VECTORS}


@pytest.mark.parametrize("case", VECTORS, ids=[case["name"] for case in VECTORS])
def test_golden_vectors(case):
    before = copy.deepcopy(case)
    assert rule.cover(case["held"], case["orders"], case["last_fill"]) == case["want"]
    assert case == before  # the inputs are read, never changed


@pytest.mark.parametrize("case", CASH_HELD, ids=[case["name"] for case in CASH_HELD])
def test_a_sale_from_holdings_counts_as_nothing_held(case):
    """v0.23.0 server review M2: what both callers pass their holdings through."""
    before = copy.deepcopy(case)
    assert rule.held_for_rule(case["exchange"], case["held"]) == case["want"]
    assert case == before


@pytest.mark.parametrize("case", SOLD, ids=[case["name"] for case in SOLD])
def test_what_is_shares_sold_out_of_the_holdings(case):
    """E58: such a row is no position, for Exit all in both modes and for the phone's cards."""
    sold = rule.sold_from_holdings(case["exchange"], case["product"], case["quantity"])
    assert sold is case["want"]


def test_the_sale_from_holdings_vector_is_what_the_rule_is_asked():
    """The vector's ``held`` is ``held_before`` through ``held_for_rule``; asked with the sale
    as a short, the rule would name the BUY limit as more than is held (the defect)."""
    case = next(c for c in VECTORS if "held_before" in c)
    assert rule.held_for_rule(case["exchange"], case["held_before"]) == case["held"]
    wrong = rule.cover(case["held_before"], case["orders"], case["last_fill"])
    assert wrong["targets"] == ["B1"] and wrong["excess_target"] == 40


def test_an_order_placed_after_the_fill_is_never_named():
    """The vector a wrong rule fails: naming every working order on a flat instrument would flag
    a fresh entry stop. The same order placed before the fill IS named, so the test cannot pass
    by naming nothing at all."""
    case = BY_NAME["flat, and a buy stop placed after the last fill is a new entry"]
    assert rule.cover(case["held"], case["orders"], case["last_fill"])["leftover"] == []
    older = [dict(case["orders"][0], placed_at=case["last_fill"]["at"] - 1)]
    answer = rule.cover(case["held"], older, case["last_fill"])
    assert answer["leftover"] == ["E1"]
    assert answer["effect"] == "opens_long"


def test_unknown_holdings_are_unchecked_not_empty():
    answer = rule.cover(None, [], None)
    assert answer["checked"] is False and answer["held"] is None
    assert rule.cover({"MIS": "many"}, [], None)["checked"] is False


def test_a_market_order_is_never_counted_or_named():
    orders = [
        {"id": "M", "side": "SELL", "remaining": 65, "pricetype": "MARKET", "product": "MIS",
         "placed_at": 1},
    ]  # fmt: skip
    answer = rule.cover({"MIS": 65}, orders, None)
    assert answer["stops"] == [] and answer["targets"] == [] and answer["covered_stop"] == 0
    flat = rule.cover({"MIS": 0}, orders, {"side": "SELL", "at": 5, "quantity": 65})
    assert flat["leftover"] == []


def test_it_takes_what_held_by_product_gives():
    """The services side hands it fills.held_by_product's answer as it is: Upstox's product
    letters, and None when the rows do not add up."""
    positions = [
        {"instrument_token": "NSE_FO|1", "product": "I", "quantity": 65, "day_buy_quantity": 65,
         "day_sell_quantity": 0},
    ]  # fmt: skip
    book = [
        {"instrument_token": "NSE_FO|1", "product": "I", "transaction_type": "BUY",
         "filled_quantity": 65, "status": "complete"},
        {"instrument_token": "NSE_FO|1", "product": "I", "transaction_type": "SELL",
         "filled_quantity": 65, "status": "complete"},
    ]  # fmt: skip
    held = fills.held_by_product(positions, book, "NSE_FO|1")
    assert held == {"I": 0}  # the row is one fill late; the corrected figure is flat
    stop = [{"id": "S", "side": "SELL", "remaining": 65, "pricetype": "SL", "product": "I",
             "placed_at": 10}]  # fmt: skip
    answer = rule.cover(held, stop, {"side": "SELL", "at": 20, "quantity": 65})
    assert answer["leftover"] == ["S"] and answer["effect"] == "opens_short"
    assert rule.cover(fills.held_by_product(positions, None, "NSE_FO|1"), stop, None) == (
        rule.cover(None, [], None)
    )


def test_the_rule_does_no_io():
    """No import beyond typing helpers: nothing to read, send, log or time with."""
    tree = ast.parse(Path(rule.__file__).read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert imported <= {"__future__", "collections.abc", "typing"}
