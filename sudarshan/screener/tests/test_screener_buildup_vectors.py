"""The build-up board's rule (M11.11, N6.2) against the vectors the phone runs too.

``vectors/buildup.json`` is read here by ``options.buildup`` and on the phone by
``frontend/src/sudarshan/options/buildup.ts``: one file, so the board and a build-up screen can
never name a move differently. Figures are whole numbers (paise, contracts), compared exactly.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest

from sudarshan.screener import catalog as cat
from sudarshan.screener import options as opt
from sudarshan.screener.types import Why

VECTORS = json.loads((Path(__file__).parent / "vectors" / "buildup.json").read_text("utf-8"))
CASES = VECTORS["cases"]
DEFAULTS = VECTORS["defaults"]


def minimums(case) -> tuple[Fraction, Fraction]:
    return (
        Fraction(case.get("min_price", DEFAULTS["min_price"])),
        Fraction(case.get("min_oi", DEFAULTS["min_oi"])),
    )


def test_the_file_is_what_both_sides_expect():
    ids = [case["id"] for case in CASES]
    assert len(ids) == len(set(ids)) and len(ids) >= 18
    assert DEFAULTS == {"min_price": "0.1", "min_oi": "1"}
    # Every state the catalogue names is in the file, and the phone's "unknown" beside them.
    assert {case["expect"] for case in CASES} == set(cat.BUILDUP_STATES) | {"unknown"}
    for case in CASES:
        assert all(isinstance(n, int) for n in case["price"]), case["id"]
        assert all(n is None or isinstance(n, int) for n in case["oi"]), case["id"]


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_a_board_state(case):
    (price_ref, price_now), (oi_ref, oi_now) = case["price"], case["oi"]
    if oi_ref is None:
        # No figure from yesterday: the screener's OI change is a reason, never a number, and
        # the board says "unknown" rather than ask the rule.
        assert case["expect"] == "unknown"
        assert isinstance(opt.oi_change_pct(oi_now, None), Why)
        return
    min_price, min_oi = minimums(case)
    assert opt.buildup(price_now, price_ref, oi_now, oi_ref, min_price, min_oi) == case["expect"]


def test_a_rule_keyed_on_open_interest_alone_would_fail_the_file():
    """Price up with OI down is short covering: the case that tells the rule from a wrong one."""
    wrong = {1: opt.LONG_BUILDUP, -1: opt.LONG_UNWINDING}
    differs = [
        case["id"]
        for case in CASES
        if case["oi"][0] is not None
        and case["expect"] in cat.BUILDUP_STATES[:4]
        and wrong[opt.moved(case["oi"][1], case["oi"][0])] != case["expect"]
    ]
    assert "B3" in differs and len(differs) >= 4
