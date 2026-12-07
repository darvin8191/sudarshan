"""The open interest, IV and delta rules (M10.2 types 5 to 7) on their hand-typed vectors
(vectors/figures.json); the phone's form reads the ``snap`` group too."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from sudarshan.alerts.market import figures
from sudarshan.feed.subscriptions import RANK

VECTORS = json.loads((Path(__file__).parent / "vectors" / "figures.json").read_text("utf-8"))


def number(value):
    """JSON cannot carry NaN or Infinity, so the vectors write them as text."""
    return float(value) if isinstance(value, str) else value


def ids(group: str):
    return [case["id"] for case in VECTORS[group]]


@pytest.mark.parametrize("case", VECTORS["oi_base"], ids=ids("oi_base"))
def test_the_base_open_interest_counts_from(case):
    kept = figures.Base(*case["kept"]) if case["kept"] else None
    got = figures.oi_base(kept, case["session"], tuple(case["last"]), case["previous"],
                          case["previous_end"], case["oi"], case["at"])  # fmt: skip
    assert list(got) == case["base"]


@pytest.mark.parametrize("case", VECTORS["oi_edges"], ids=ids("oi_edges"))
def test_open_interest_edges(case):
    got = figures.oi_edges(case["base"], Decimal(case["percent"]))
    if case["up"] is None:
        assert got is None
        return
    up, down = got
    assert up == case["up"]
    assert down == (-figures.NEVER if case["down"] is None else case["down"])


@pytest.mark.parametrize("case", VECTORS["buildup"], ids=ids("buildup"))
def test_build_up_needs_the_price_on_its_side(case):
    edges = figures.oi_edges(case["base"], Decimal(case["percent"]))
    side = figures.price_side(case["price"], case["close"])
    up, down = figures.buildup_edges(case["state"], edges, side)
    assert (case["oi"] >= up or case["oi"] <= down) is case["meets"]


def test_a_rule_keyed_on_open_interest_alone_would_fail_these():
    """U2 and U7: the open interest alone meets the change rule's edge, the build-up does not."""
    for case in VECTORS["buildup"]:
        if case["id"] in ("U2", "U7"):
            up, down = figures.oi_edges(case["base"], Decimal(case["percent"]))
            assert case["oi"] >= up or case["oi"] <= down
            assert case["meets"] is False


@pytest.mark.parametrize("case", VECTORS["iv"], ids=ids("iv"))
def test_iv_in_hundredths_of_a_percent_point(case):
    if "level" in case:
        assert figures.level_edges("iv", Decimal(case["level"])) == (case["up"], case["down"])
        return
    assert figures.iv_of({"iv": number(case["iv"])}, case["unit"]) == case["value"]


def test_an_iv_without_a_unit_is_never_judged():
    assert figures.value("iv", {"iv": 18.5}, None) == figures.IV_UNIT_UNSET
    assert figures.value("iv", {"iv": 18.5}, "points") == figures.IV_UNIT_UNSET
    assert figures.value("iv", {}, "percent") == figures.WAITING_IV
    assert figures.value("iv", {"iv": 18.5}, "percent") == 1850


@pytest.mark.parametrize("case", VECTORS["delta"], ids=ids("delta"))
def test_delta_without_its_sign(case):
    if "level" in case:
        assert figures.level_edges("delta", Decimal(case["level"])) == (case["up"], case["down"])
        return
    frame = {} if case["delta"] is None else {"greeks": {"delta": number(case["delta"])}}
    assert figures.delta_of(frame) == case["value"]


@pytest.mark.parametrize("case", VECTORS["snap"], ids=ids("snap"))
def test_what_the_form_shows_for_typed_text(case):
    assert figures.snap(case["what"], case["typed"]) == case["shown"]


def test_waiting_codes():
    assert figures.value("oi", {"oi": 0}) == figures.WAITING_OI
    assert figures.value("oi", {"oi": 1290000.0}) == 1290000
    assert figures.value("oi", {"oi": True}) == figures.WAITING_OI
    assert figures.value("delta", {"greeks": {}}) == figures.WAITING_GREEKS
    assert figures.value("delta", {"greeks": {"delta": -0.31}}) == 3100


def test_change_in_percent():
    assert figures.change_percent(1420000, 1290000) == Decimal("10.1")
    assert figures.change_percent(950, 1000) == Decimal("-5.0")


def test_the_modes_rank_as_the_feed_ranks_them():
    assert all(RANK[mode] == rank for mode, rank in figures.MODE_RANK.items())
    assert figures.highest(["ltpc", "option_greeks"]) == "option_greeks"
    assert figures.highest(["option_greeks", "full", "ltpc"]) == "full"
    assert figures.highest(["ltpc"]) == "ltpc"
