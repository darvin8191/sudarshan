"""The TradingView export mapping (W20) against hand-typed vectors, and back through W18's
import."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tv_vectors import IMPORT, read, terms

from sudarshan.watchlists import tvexport
from sudarshan.watchlists.words import tvexport as words

V = json.loads((Path(__file__).parent / "vectors" / "tvexport.json").read_text(encoding="utf-8"))


def entry(spec: str) -> tvexport.Entry:
    p = spec.split()
    if p[0] == "follow":
        ex, _, sym = p[1].partition(":")
        return tvexport.Entry("follow", ex, sym, p[2])
    if p[0] == "fut":
        ex, _, sym = p[1].partition(":")
        return tvexport.Entry("row", ex, sym, None, "FUT", p[3], None, p[2])
    if p[0] == "opt":
        ex, _, sym = p[1].partition(":")
        return tvexport.Entry("row", ex, sym, None, p[5], p[3], float(p[4]), p[2], p[6] == "today")
    ex, _, sym = p[0].partition(":")
    return tvexport.Entry("row", ex, sym)


def contract(exchange: str, symbol: str) -> tvexport.Entry:
    """The entry of a contract from its own name, as the master's row would give it."""
    under, expiry, side, strike = terms(symbol)
    return tvexport.Entry("row", exchange, symbol, None, side, expiry, strike, under)


def blocks(case):
    return [tvexport.Block(name, tuple(entry(s) for s in specs)) for name, specs in case["blocks"]]


def flat(item):
    return f"{item.kind} {item.exchange}:{item.symbol}" + (f" {item.rule}" if item.rule else "")


@pytest.mark.parametrize("c", V["cases"], ids=lambda c: c["name"])
def test_vectors(c):
    out = tvexport.build(blocks(c))
    assert out.text == c["text"]
    assert (out.symbols, out.sections) == (c["symbols"], c["sections"])
    assert out.commas == c.get("commas", 0) and out.repeats == c.get("repeats", 0)
    assert len(out.follows) == c.get("follows", 0)
    assert len(out.contracts) == c.get("contracts", 0)
    assert [list(x) for x in out.cuts] == c.get("cuts", [])


@pytest.mark.parametrize("c", [c for c in V["cases"] if "roundtrip" in c], ids=lambda c: c["name"])
def test_export_then_import_gives_the_same_symbols_and_sections(c):
    plan = read(tvexport.build(blocks(c)).text)
    assert plan.cuts == () and plan.repeats == 0
    assert [[s.name, [flat(i) for i in s.items]] for s in plan.sections] == c["roundtrip"]


def test_every_import_vector_that_matched_exports_back_to_itself():
    """The reverse of W18's own vectors: what an import made is what an export writes back."""
    for c in IMPORT["cases"]:
        if "follow_room" in c or c["matched"] == 0 or c["name"].startswith("a repeated section"):
            continue
        plan = read(c["text"])
        bl = []
        for sec in plan.sections:
            ents = []
            for i in sec.items:
                if i.kind == "follow":
                    ents.append(tvexport.Entry("follow", i.exchange, i.symbol, i.rule))
                elif i.exchange in ("NFO", "BFO"):
                    ents.append(contract(i.exchange, i.symbol))
                else:
                    ents.append(tvexport.Entry("row", i.exchange, i.symbol))
            bl.append(tvexport.Block(sec.name, tuple(ents)))
        again = read(tvexport.build(bl).text)
        shape = lambda p: [[s.name, [flat(i) for i in s.items]] for s in p.sections]  # noqa: E731
        assert shape(again) == shape(plan), c["name"]


def test_a_section_name_is_never_split_by_the_text():
    out = tvexport.build([tvexport.Block("A,B,C", (tvexport.Entry("row", "NSE", "TCS"),))])
    assert out.text == "###ABC,NSE:TCS" and "," not in out.text.split(",")[0].lstrip("#")
    assert len(read(out.text).sections) == 1


def test_the_words():
    c = next(c for c in V["cases"] if c["name"].startswith("a comma"))
    out = tvexport.build(blocks(c))
    assert words.all_words("Swing", out) == [
        "Swing: 3 symbols in 3 sections, ready for TradingView.",
        "2 section names had a comma, which TradingView cannot read; it was left out.",
    ]
    one = tvexport.build([tvexport.Block("A,B", ())])
    assert words.commas(one.commas) == (
        "1 section name had a comma, which TradingView cannot read; it was left out."
    )
    c = next(c for c in V["cases"] if c["name"].startswith("rows that follow"))
    said = words.all_words("Swing", tvexport.build(blocks(c)))
    assert (
        said[1]
        == "NSE:NIFTY1! is the current-month future of NIFTY, and follows it on TradingView."
    )
    assert (
        said[2] == "NSE:NIFTY2! is the next-month future of NIFTY, and follows it on TradingView."
    )
    assert said[6] == (
        "BSE:BSX1! is the current-month future of SENSEX, and follows it on TradingView."
    )
    c = next(c for c in V["cases"] if c["name"] == "a contract an ATM or strike row shows today")
    assert words.all_words("Swing", tvexport.build(blocks(c)))[1:] == [
        "3 at-the-money or strike rows were written as the contract they show today: "
        "NSE:NIFTY261124C25800, NSE:NIFTY261124P25800, BSE:BSX261126C80000. "
        "They will not follow the price on TradingView.",
    ]
    c = next(c for c in V["cases"] if c["name"].startswith("what has no"))
    said = words.all_words("Swing", tvexport.build(blocks(c)))
    assert said[1:] == [
        "These indices have no name TradingView reads: NSE_INDEX:NIFTYBANKX.",
        "These are on exchanges TradingView lists cannot take here, so they are left out: "
        "MCX:GOLDM26DEC26FUT, CDS:USDINR26NOV26FUT, GOLD.",
        "BSE names a share's futures and options by a code of its own, which is not known here, "
        "so they are left out: RELIANCE, BFO:RELIANCE28JAN27FUT, BFO:RELIANCE28JAN271300CE.",
    ]


def test_a_contract_whose_details_the_master_does_not_give_is_left_out():
    row = tvexport.Entry("row", "NFO", "NIFTY25JAN27FUT", None, "FUT", None, None, "NIFTY")
    assert tvexport.tv_symbol(row) == (None, "no_form")
    option = tvexport.Entry("row", "NFO", "X", None, "CE", "2027-01-25", None, "NIFTY")
    assert tvexport.tv_symbol(option) == (None, "no_form")


def test_a_list_of_nothing_tradingview_can_take_says_so():
    nothing = tvexport.build(
        [tvexport.Block(None, (tvexport.Entry("row", "MCX", "GOLD", None, "FUT"),))]
    )
    assert (
        words.all_words("Swing", nothing)[0] == "Nothing in Swing can be exported to TradingView."
    )
    assert "—" not in json.dumps(V)
