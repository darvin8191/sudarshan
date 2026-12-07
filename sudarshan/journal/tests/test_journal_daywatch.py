"""The day's figure and its levels (N12.1, M16.6): the vectors, and the record's fold."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sudarshan.journal.core import daywatch

DATA = json.loads((Path(__file__).parent / "vectors" / "daywatch.json").read_text(encoding="utf-8"))
TODAY, NOW = DATA["today"], DATA["now_ms"]


@pytest.mark.parametrize("vec", DATA["figures"], ids=[v["id"] for v in DATA["figures"]])
def test_day_figure_vector(vec):
    assert daywatch.day_figure(vec["trades"], TODAY, NOW) == vec["expect"]


@pytest.mark.parametrize("vec", DATA["levels"], ids=[v["id"] for v in DATA["levels"]])
def test_level_vector(vec):
    figure = {"pnl_paise": vec["pnl_paise"], "fresh": vec["fresh"]}
    assert daywatch.judge(vec["levels"], figure, vec["best"], vec["spoken"]) == vec["expect"]


def test_a_carried_long_is_measured_from_the_previous_close_never_from_its_entry():
    """Fails if the rule were wrong: from the entry (90) the day would read 14 a unit."""
    (vec,) = [v for v in DATA["figures"] if v["id"].startswith("D2-")]
    got = daywatch.day_figure(vec["trades"], TODAY, NOW)["pnl_paise"]
    assert got == 4 * 65 * 100 and got != 14 * 65 * 100


def test_the_sum_is_rounded_once_not_trade_by_trade():
    leg = {"role": "entry", "qty": 1, "price_u": 1_000_000, "day": TODAY}
    trade = {"mode": "live", "side": "long", "last_u": 1_000_049, "tick_ms": NOW,
             "session_open": True, "legs": [leg]}  # fmt: skip
    # 0.49 paise each: three make 1.47 paise, which is 1, where rounding each first gives 0
    assert daywatch.day_figure([trade] * 3, TODAY, NOW)["pnl_paise"] == 1


def figure(pnl, fresh=True, open_trades=1):
    return {"pnl_paise": pnl, "open_trades": open_trades, "closed_trades": 0, "fresh": fresh,
            "waiting": 0 if fresh else 1, "approximate": False}  # fmt: skip


def test_the_record_keeps_best_and_worst_of_fresh_figures_with_their_first_instants():
    state = daywatch.new_day(TODAY)
    for pnl, fresh, at in ((-115_000, True, NOW), (420_000, True, NOW + 1_000),
                           (420_000, True, NOW + 2_000), (990_000, False, NOW + 3_000),
                           (-115_000, True, NOW + 4_000)):  # fmt: skip
        state = daywatch.observe(state, figure(pnl, fresh), at)
    assert state["best"] == [420_000, NOW + 1_000]  # the stale 9,900.00 never counts
    assert state["worst"] == [-115_000, NOW]


def test_a_minutes_row_is_its_last_fresh_figure_and_says_when_it_was_not_complete():
    minute = daywatch.minute_of(NOW)
    assert minute == 10 * 60 + 42
    state = daywatch.new_day(TODAY)
    assert daywatch.minute_row(state, minute) is None  # no figure yet: no row
    state = daywatch.observe(state, figure(10_000), NOW)
    state = daywatch.observe(state, figure(30_000), NOW + 5_000)
    state = daywatch.observe(state, figure(20_000), NOW + 9_000)
    assert daywatch.minute_row(state, minute) == {
        "minute": minute, "pnl_paise": 20_000, "open_trades": 1, "complete": True,
        "high_paise": 30_000, "high_ms": NOW + 5_000, "low_paise": 10_000, "low_ms": NOW,
    }  # fmt: skip
    state = daywatch.observe(state, figure(-70_000, fresh=False), NOW + 60_000)
    row = daywatch.minute_row(state, minute + 1)
    # incomplete: the last fresh figure is kept, never the stale one, and no high or low
    assert (row["pnl_paise"], row["complete"], row["high_paise"]) == (20_000, False, None)


def test_a_restart_reads_best_and_worst_back_from_the_kept_minutes():
    rows = [
        {"pnl_paise": 100, "complete": True, "high_paise": 500, "high_ms": 7, "low_paise": -20, "low_ms": 3},
        {"pnl_paise": -5, "complete": True, "high_paise": 500, "high_ms": 9, "low_paise": -90, "low_ms": 8},
        {"pnl_paise": -5, "complete": False, "high_paise": None, "high_ms": None, "low_paise": None, "low_ms": None},
    ]  # fmt: skip
    assert daywatch.extremes(rows) == ([500, 7], [-90, 8])
    assert daywatch.extremes([]) == (None, None)
    assert daywatch.under_water_minutes(rows) == 1
