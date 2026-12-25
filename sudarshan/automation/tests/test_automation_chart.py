"""A TradingView chart's name, read (M12.10, piece C6): every form it documents for Indian charts."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sudarshan.automation import chart as charts
from sudarshan.automation import contract, words

VECTORS = json.loads((Path(__file__).parent / "symbol_vectors.json").read_text())


@pytest.mark.parametrize(
    ("name", "form", "names", "terms"),
    [
        ("NSE:RELIANCE", "share", ("RELIANCE",), {}),
        ("nse:m_m", "share", ("M_M", "M-M", "M&M"), {}),
        ("NSE:RELIANCE1!", "monthly", ("RELIANCE",), {"rule": "month"}),
        ("NSE:BAJAJ_AUTO2!", "monthly", ("BAJAJ_AUTO", "BAJAJ-AUTO", "BAJAJ&AUTO"), {"rule": "next_month"}),
        ("NSE:NIFTYNXT501!", "monthly", ("NIFTYNXT50",), {"rule": "month"}),
        ("NSE:CNXFINANCE1!", "monthly", ("FINNIFTY",), {"rule": "month"}),
        ("BSE:BSX1!", "monthly", ("SENSEX",), {"rule": "month"}),
        ("BSE:BKX2!", "monthly", ("BANKEX",), {"rule": "next_month"}),
        ("BSE:SX501!", "monthly", ("SENSEX50",), {"rule": "month"}),
        ("BSE:RELI1!", "monthly", (), {"rule": "month"}),
        ("NSE:BSX1!", "monthly", ("BSX",), {"rule": "month"}),  # BSE's codes are BSE's alone
        ("NSE:NIFTYZ2026", "dated", ("NIFTY",), {"month": "2026-12"}),
        ("NSE:TECHMZ2026", "dated", ("TECHM",), {"month": "2026-12"}),
        ("NSE:M_MK2027", "dated", ("M_M", "M-M", "M&M"), {"month": "2027-05"}),
        ("BSE:SX50H2027", "dated", ("SENSEX50",), {"month": "2027-03"}),
        ("NSE:NIFTY261124C25000", "option", ("NIFTY",), {"expiry": "2026-11-24", "side": "CE", "strike": "25000"}),
        ("NSE:NIFTY261124P24950.5", "option", ("NIFTY",), {"side": "PE", "strike": "24950.5"}),
        ("NSE:NIFTY261124P24950.0", "option", ("NIFTY",), {"side": "PE", "strike": "24950"}),
        ("NSE:NIFTY261324C25000", "option", ("NIFTY",), {"expiry": None}),
        ("BSE:SENSEX261126C80000", "option", (), {"expiry": "2026-11-26"}),
    ],
)  # fmt: skip
def test_each_form(name, form, names, terms):
    got = charts.read(name)
    assert (got.form, got.names) == (form, names)
    assert {key: getattr(got, key) for key in terms} == terms
    assert got.fo == {"NSE": "NFO", "BSE": "BFO"}[got.exchange]


@pytest.mark.parametrize(
    "name", ["", None, "NIFTY1!", "NFO:NIFTY1!", "NYMEX:CL1!", "NSE:", "NSE:A B"]
)
def test_what_is_no_indian_chart(name):
    assert charts.read(name) is None


def test_every_month_letter_is_its_own_month():
    letters = {charts.read(f"NSE:NIFTY{x}2027").month: x for x in charts.MONTH_LETTERS}
    assert sorted(letters) == [f"2027-{n:02d}" for n in range(1, 13)]
    assert letters["2027-01"] == "F" and letters["2027-06"] == "M" and letters["2027-12"] == "Z"
    # a letter that is no month's leaves the name a share's, which the contract list then refuses
    assert charts.read("NSE:NIFTYA2027").form == charts.SHARE


@pytest.mark.parametrize(("chart", "lots"), VECTORS["in_lots"]["charts"])
def test_what_is_sized_in_lots(chart, lots):
    """The page's form decides the same from the same list (StrategySheet.lots.test.ts)."""
    assert (charts.read(chart).form != charts.SHARE) is lots


def test_the_chart_that_moves_on_by_itself():
    assert charts.read("NSE:NIFTYZ2026").follows == "NSE:NIFTY1!"
    assert charts.read("NSE:M_MK2027").follows == "NSE:M_M1!"
    assert charts.read("BSE:BSXZ2026").follows == "BSE:BSX1!"  # as TradingView names it


@pytest.mark.parametrize(
    ("chart", "exchange", "underlying", "rule", "key"),
    [
        ("NSE:RELIANCE1!", "NFO", "RELIANCE", "month", "NFO:RELIANCE:FUT"),
        ("NSE:RELIANCEZ2026", "NFO", "RELIANCE", None, "NFO:RELIANCE:FUT"),
        ("NSE:M_M2!", "NFO", "M_M", "next_month", "NFO:M_M:FUT"),
        ("BSE:BSX1!", "BFO", "SENSEX", "month", "BFO:SENSEX:FUT"),
        ("BSE:SENSEX2!", "BFO", "SENSEX", "next_month", "BFO:SENSEX:FUT"),
        ("BSE:SX50Z2026", "BFO", "SENSEX50", None, "BFO:SENSEX50:FUT"),
    ],
)
def test_a_strategy_on_a_futures_chart(chart, exchange, underlying, rule, key):
    form = {"name": "S", "kind": "same", "chart": chart, "lots": 1}
    got = contract.clean({**form, "product": "NRML"})
    assert (got["exchange"], got["underlying"], got["expiry_rule"]) == (exchange, underlying, rule)
    assert (got["contract_key"], got["lots"], got["quantity"]) == (key, 1, None)
    assert got["roll_on_expiry_day"] is True  # a carry position keeps off a contract's last day
    with pytest.raises(contract.Refused, match="Futures and options take"):
        contract.clean({**form, "product": "CNC"})


def test_a_share_is_one_contract_however_it_is_named():
    """Two strategies must not own one contract: the form names ``M&M``, the chart ``M_M``."""

    def key(**form):
        product = "MIS"
        return contract.clean({"name": "S", "product": product, "quantity": 1, **form})[
            "contract_key"
        ]

    future = key(kind="future", underlying="M&M")
    assert future == key(kind="same", chart="NSE:M_M1!") == key(kind="same", chart="NSE:M_MZ2026")
    assert key(kind="same", chart="NSE:M_M") == key(kind="same", chart="NSE:M&M") == "NSE:M_M"
    assert key(kind="future", underlying="BAJAJ-AUTO") == key(kind="same", chart="NSE:BAJAJ_AUTO1!")
    assert key(kind="future", underlying="SENSEX", exchange="BFO") == key(
        kind="same", chart="BSE:BSX1!"
    )
    assert key(kind="future", underlying="RELIANCE") != key(
        kind="future", underlying="RELIANCE", exchange="BFO"
    )


@pytest.mark.parametrize(
    ("chart", "says"),
    [
        ("BSE:RELI1!", "cannot tell whose future BSE:RELI1! is"),
        ("BSE:RELIZ2026", "cannot tell whose future BSE:RELIZ2026 is"),
        ("BSE:SENSEX261126C80000", "cannot read the chart name of a BSE option yet"),
        ("NSE:NIFTY3!", "ends in 1! (this month's) or 2! (next month's)"),
        ("NSE:NIFTY!", "ends in 1! (this month's) or 2! (next month's)"),
        # a month digit typed twice is not next month's future of "RELIANCE1" (review, finding 6)
        ("NSE:RELIANCE12!", "ends in 1! (this month's) or 2! (next month's)"),
        ("NSE:RELIANCE21!", "ends in 1! (this month's) or 2! (next month's)"),
        ("BSE:BSX11!", "ends in 1! (this month's) or 2! (next month's)"),
        ("NYMEX:CL1!", "The chart must be an NSE or BSE chart."),
    ],
)
def test_a_chart_that_is_not_read_is_refused_when_it_is_saved(chart, says):
    form = {
        "name": "S",
        "kind": "same",
        "chart": chart,
        "product": "MIS",
        "lots": 1,
        "direction": "long",
    }
    with pytest.raises(contract.Refused) as refused:
        contract.clean(form)
    assert says in str(refused.value) and refused.value.field == "chart"


@pytest.mark.parametrize("chart", ["BSE:RELI1!", "BSE:SENSEX261126C80000", "NSE:NIFTY3!"])
def test_a_strategy_that_names_its_contract_may_follow_any_chart(chart):
    """The sentence says to choose a future or an option: that form then saves."""
    got = contract.clean(
        {"name": "S", "kind": "future", "underlying": "RELIANCE", "exchange": "BFO", "chart": chart,
         "product": "MIS"}
    )  # fmt: skip
    assert got["chart"] == chart and got["contract_key"] == "BFO:RELIANCE:FUT"


def test_what_each_refusal_says_to_do():
    said = {reason: words.not_mapped("ORB", reason, what) for reason, what in (
        ("expired", "NSE:NIFTYX2026"), ("not_yet", "NSE:RELIANCEH2027"), ("last_day", "BSE:BSXZ2026"),
        ("unread", "BSE:RELI1!"), ("no_expiry", "SBIN"),
    )}  # fmt: skip
    assert said["expired"] == (
        "ORB: the November 2026 future of NIFTY has stopped trading. Nothing was sent. Put the "
        "alert on the chart NSE:NIFTY1!, which moves to the next month by itself, and write that "
        "chart in the strategy."
    )
    assert said["not_yet"].startswith(
        "ORB: the March 2027 future of RELIANCE is not in today's contract list yet. Nothing was sent."
    )
    assert said["last_day"].startswith(
        "ORB: the December 2026 future of SENSEX stops trading today"
    )
    assert "the chart BSE:BSX1! and write" in said["last_day"]
    assert said["unread"] == (
        "ORB: SUDARSHAN cannot tell whose future BSE:RELI1! is, because BSE's charts name a share "
        "by a code. Nothing was sent. Open the strategy. Choose A future as what the strategy "
        "trades, and name the share, such as RELIANCE, and BFO."
    )
    assert said["no_expiry"].endswith(
        "Check the name in the strategy, and that SBIN still has futures."
    )
    assert all("Nothing was sent." in text for text in said.values())


def test_every_chart_a_vector_refuses_has_a_sentence_of_its_own():
    """A reason with no sentence would fall back to "cannot match to a contract"."""
    fallback = re.compile(r"cannot match to a contract")
    for case in VECTORS["cases"]:
        reason = case["expect"].get("unmapped")
        if reason and reason not in ("unknown", "too_close", "nothing_held"):
            said = words.not_mapped("ORB", reason, case["expect"].get("what", "NIFTY"))
            assert not fallback.search(said), reason
