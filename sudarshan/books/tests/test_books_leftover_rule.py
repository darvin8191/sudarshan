"""Which order left working may be cancelled by itself (M5.20, N10.4): every row of the table
(leftover_table.py) through the rule, and what the rule must never do."""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

import pytest
from leftover_table import CASES, OPEN, rule_fills, rule_orders

from sudarshan.books import leftover_rule as rule

BY_NAME = {case.name: case for case in CASES}
PAIR = BY_NAME["the target fills and closes the position: the stop is cancelled"]


def judged(case, **changes):
    asked = {
        "exchange": case.exchange, "held": case.held(), "orders": rule_orders(case),
        "fills": rule_fills(case), "now": case.moment(),
    }  # fmt: skip
    return rule.judge(**{**asked, **changes})


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_the_table(case):
    said = judged(case)
    assert (said.state, set(said.cancel), dict(said.left)) == (
        case.state, set(case.cancel), case.left,
    )  # fmt: skip
    assert not set(said.cancel) & set(said.left)


def test_the_names_are_one_each():
    assert len(BY_NAME) == len(CASES)


def test_an_order_is_cancelled_only_when_nothing_at_all_is_held():
    for held in ({"MIS": 65}, {"MIS": -65}, {"MIS": 0, "NRML": 65}, {"MIS": 65, "NRML": -65}):
        assert judged(PAIR, held=held) == rule.Verdict(rule.HELD)


def test_a_product_the_positions_do_not_list_is_never_read_as_flat():
    """v0.27.0 review 1: the closing order's product must have a row, even one at 0."""
    assert judged(PAIR, listed=frozenset({"MIS"})).cancel == ("S",)
    assert judged(PAIR, listed=frozenset({"MIS", "NRML"})).cancel == ("S",)
    for listed in (frozenset(), frozenset({"NRML"}), frozenset({"CNC"})):
        assert judged(PAIR, listed=listed) == rule.Verdict(rule.UNCHECKED)
    # held stays held, and what cannot be worked out stays so, whatever is listed
    assert judged(PAIR, held={"MIS": 65}, listed=frozenset()).state == rule.HELD
    assert judged(PAIR, held=None, listed=frozenset({"MIS"})).state == rule.UNCHECKED


def test_books_that_cannot_be_worked_out_cancel_nothing():
    orders, fills = rule_orders(PAIR), rule_fills(PAIR)
    assert judged(PAIR, held=None).state == rule.UNCHECKED
    # a trade the order book does not list, a fill the trade book does not, one order twice
    assert judged(PAIR, fills=[*fills, dataclasses.replace(fills[0], order_id="?")]).state == (
        rule.UNCHECKED
    )
    assert judged(PAIR, fills=fills[1:]).state == rule.UNCHECKED
    assert judged(PAIR, fills=[dataclasses.replace(fills[0], quantity=0), fills[1]]).state == (
        rule.UNCHECKED
    )
    assert judged(PAIR, orders=[*orders, orders[0]]).state == rule.UNCHECKED
    assert judged(PAIR, orders=[], fills=[]).state == rule.NOT_A_PAIR


def test_an_order_with_no_readable_time_is_told_not_cancelled():
    orders = [dataclasses.replace(o, placed_at=None if o.id == "S" else o.placed_at)
              for o in rule_orders(PAIR)]  # fmt: skip
    said = judged(PAIR, orders=orders)
    assert said.cancel == () and said.left == {"S": rule.NOT_KNOWN}


def test_the_three_minutes_run_from_the_closing_fill():
    last = OPEN + 60 * 60.0
    assert judged(PAIR, now=last + rule.FRESH_S).cancel == ("S",)
    late = judged(PAIR, now=last + rule.FRESH_S + 1)
    assert late.cancel == () and late.left == {"S": rule.STALE}


def test_only_the_side_that_closes_is_ever_named():
    """Whatever the table's case, an order on the other side is neither cancelled nor named."""
    for case in CASES:
        said = judged(case)
        sides = {o.id: o.side for o in rule_orders(case)}
        named = {*said.cancel, *said.left}
        assert {sides[each] for each in named} <= {sides.get(said.closed_by, "")}


def test_the_rule_does_no_io():
    """No import beyond typing helpers: nothing to read, send, log or time with."""
    tree = ast.parse(Path(rule.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert imported <= {"__future__", "collections.abc", "dataclasses"}
