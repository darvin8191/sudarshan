"""ETFs counted by the owner's tag (etf.json, v0.26.0): a share's rules, one exemption with the
shares, how many are said for the CA, and nothing counted without the tag."""

from __future__ import annotations

import pytest
from tax_vector_tools import cases, picked

from sudarshan.tax import classify, pack, words
from sudarshan.tax.model import Action, OpeningLot, Trade, build

ROWS = {"trades": Trade, "opening": OpeningLot, "actions": Action}


def packed(given: dict) -> dict:
    values = {key: value for key, value in given.items() if key not in ROWS}
    values.update(
        {key: tuple(build(cls, r) for r in given.get(key, ())) for key, cls in ROWS.items()}
    )
    return pack.build_pack(pack.PackInputs(**values))


@pytest.mark.parametrize("case", cases("etf.json"))
def test_a_tagged_etf_is_worked_out_as_a_share(case):
    got, out = packed(case["in"]), case["out"]
    cg, spec = got["capital_gains"], got["business"]["speculative"]
    sales = sorted(
        [*cg["schedule"], *cg["needs_fmv"], *cg["unknown_cost"]],
        key=lambda g: (g["sale_day"], g["acquired_day"], -g["cost_paise"]),
    )
    assert picked(sales, out["sales"]) == out["sales"]
    assert {
        "st_gain": cg["st_gain_paise"], "st_loss": cg["st_loss_paise"],
        "lt_gain": cg["lt_gain_paise"], "lt_loss": cg["lt_loss_paise"],
        "exemption": cg["exemption"]["used_paise"], "st_taxable": cg["taxable"]["st_paise"],
        "lt_taxable": cg["taxable"]["lt_paise"], "tax": cg["indicative_tax"]["tax_paise"],
        "cess": cg["indicative_tax"]["cess_paise"], "intraday": spec["gross_paise"],
        "turnover": spec["turnover_paise"],
    } == out["figures"]  # fmt: skip
    assert [e["isin"] for e in got["equity_etfs"]] == out["etfs"]
    said = [n for n in got["notes"] if "by your own tag" in n]
    assert said == ([words.equity_etfs(out["etfs"])] if out["etfs"] else [])


@pytest.mark.parametrize("name", ["E-UNTAGGED", "E-CLASS-IS-NOT-A-TAG"])
def test_an_etf_without_the_tag_is_listed_with_its_value_and_what_to_do(name):
    case = next(p.values[0] for p in cases("etf.json") if p.id == name)
    got = packed(case["in"])
    assert got["not_computed_sales"] == [
        {"instrument": "INF000D01015", "day": 20260810, "amount_paise": 28_000_000,
         "why": words.WHY_NOT["etf_unit"]}
    ]  # fmt: skip
    assert got["not_computed"][0] == words.not_computed_sales(1, "Rs 2,80,000")


@pytest.mark.parametrize("case", cases("classify.json", "etf_kind"))
def test_which_etfs_are_never_offered_the_tag(case):
    assert classify.etf_kind(case["in"]["names"]) == case["out"]


def test_the_count_is_said_for_one_and_for_many():
    assert words.equity_etfs(["INF000D01015"]) == (
        "1 holding is counted as an equity ETF, taxed like shares, by your own tag: INF000D01015. "
        "Your CA should confirm that it is an equity ETF."
    )
    assert words.equity_etfs(["INF000D01015", "INF000E01013"]) == (
        "2 holdings are counted as equity ETFs, taxed like shares, by your own tag: INF000D01015, "
        "INF000E01013. Your CA should confirm that each is an equity ETF."
    )


def test_every_kind_that_is_never_offered_has_its_words():
    assert set(words.ETF_NOUNS) == set(classify.ETF_KINDS)
    for kind in classify.ETF_KINDS:
        assert words.etf_not_equity(kind).startswith(f"This is {words.ETF_NOUNS[kind]} by its")
