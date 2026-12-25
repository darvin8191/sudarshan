"""Net worth's core on its golden vectors (M7.41), and what must hold whatever the numbers are.

vectors/networth.json is written by make_networth.py, whose rupee figures are typed by hand; the
phone's networth.ts runs the same ``figures``."""

from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from sudarshan.portfolio.core import history, networth
from sudarshan.portfolio.core.money import value_paise
from sudarshan.portfolio.upstox import held_qty_u

FILE = json.loads((Path(__file__).parent / "vectors" / "networth.json").read_text("utf-8"))


def by_id(name):
    return pytest.mark.parametrize("case", FILE[name], ids=lambda case: case["id"])


@by_id("figures")
def test_the_figures_of_the_family_and_of_each_member(case):
    for asked in case["asked"]:
        assert networth.figures(case["parts"], asked["member_id"]) == asked["expect"], case["why"]


@by_id("cash")
def test_the_trading_accounts_own_money(case):
    got = networth.cash_of(case["funds"])
    want = case["expect"]
    if want is None:
        assert got is None
    else:
        assert got == (want["free"], want["held"], want["unsettled"])
        assert got.paise == want["paise"]


@by_id("lines")
def test_a_day_without_every_figure_is_a_gap(case):
    layers = [dict(layer) for layer in case["layers"]]
    got = networth.line(case["days"], layers, case["loans"])
    assert [list(point) for point in got] == case["expect"], case["why"]


@by_id("values")
def test_the_closing_value_of_the_lines(case):
    quotes = {int(key): history.Quotes.of(row) for key, row in case["quotes"].items()}
    got = networth.value_days([tuple(c) for c in case["changes"]], quotes, case["days"])
    assert [list(pair) for pair in got.items()] == case["expect"], case["why"]


def test_the_upstox_shares_are_worth_what_the_upstox_tab_says_whatever_is_still_arriving():
    case = FILE["held"]
    counted = sum(value_paise(held_qty_u(r), r["last_price_u"]) for r in case["holdings"])
    found = networth.figures([case["part"]])
    assert found["assets_paise"] == counted == case["value_paise"], case["why"]
    assert found["today"]["paise"] == case["today_paise"]


def test_the_members_and_the_bars_add_up_to_the_family_whatever_the_numbers_are():
    draw = random.Random(41)
    for _ in range(300):
        parts = []
        for ident in range(draw.randint(0, 6)):
            rows = [{
                "asset": {"id": n, "kind": "listed", "asset_class": draw.choice(["equity", "gold"])},
                "known_class": draw.random() < 0.8, "today_mode": "ok",
                "price": {"price_u": draw.choice([None, draw.randint(1, 10**8)]),
                          "prev_close_u": draw.choice([None, draw.randint(1, 10**8)])},
                "lines": [{"account_id": a, "qty_u": draw.randint(0, 10**9), "open_qty_u": 0,
                           "cost_paise": draw.randint(0, 10**9), "in_today_paise": 0,
                           "out_today_paise": 0} for a in range(draw.randint(1, 3))],
            } for n in range(draw.randint(0, 4))]  # fmt: skip
            parts.append({
                "key": "tab", "tab_id": ident, "name": f"T{ident}", "rows": rows,
                "member_id": draw.choice([1, 2, 3, None]),
                "state": draw.choice(["ok", "ok", "stale", "unavailable"]),
                "cash_paise": draw.choice([None, draw.randint(-(10**6), 10**9)]),
                "closed_today_paise": draw.choice([0, None, draw.randint(-(10**6), 10**6)]),
                "closed_today_base_paise": 0,
                "loans": [{"asset_id": 1, "outstanding_paise": draw.randint(0, 10**9)}],
            })  # fmt: skip
        whole = networth.figures(parts)
        assert whole["net_paise"] == whole["assets_paise"] - whole["loans_paise"]
        assert sum(kind["paise"] for kind in whole["kinds"]) == whole["assets_paise"]
        for key in ("assets_paise", "loans_paise", "net_paise"):
            assert sum(member[key] for member in whole["members"]) == whole[key]
        for member in whole["members"]:
            if member["member_id"] is not None:
                alone = networth.figures(parts, member["member_id"])
                assert alone["members"] == [member]
                assert alone["net_paise"] == member["net_paise"]
        gone = [part["name"] for part in parts if part["state"] == "unavailable"]
        assert whole["missing"] == gone
