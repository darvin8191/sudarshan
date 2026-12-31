"""OpenAlgo's research tools as the owner's connection offers them: what they work out is right and
says what it means. Each was wrong at the first real reads, on 31 Dec 2026. Prices are invented.

E87: ``ta.supertrend`` gives -1 while the trend is up (its line below the price) and +1 while it is
down, the opposite of what the sign reads like. The tools had it reversed: NIFTY stood 330 points above
its line and the answer's own legend called that "down"; a flip up came as "bearish", and the filter for
bullish instruments let the falling ones through.
E88: the beta was one of rupees against points (RELIANCE 0.06 to NIFTY), and the correlation one of
prices. E89: the highest high and the lowest low of the last bars came as null."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from sudarshan.assistant import policy
from utils.mcp_tool_registry import _load_mcpserver_module

UP, DOWN = np.linspace(100, 160, 60), np.linspace(159, 90, 50)
LEGS = {
    "RISING": np.concatenate([UP, DOWN, np.linspace(91, 170, 60)]),
    "FALLING": np.concatenate([DOWN, UP, DOWN]),
}


def candles(symbol: str, *_args) -> pd.DataFrame:
    close = LEGS[symbol]
    days = pd.date_range("2026-01-05", periods=len(close), freq="B")
    return pd.DataFrame(
        {"open": close, "high": close + 1, "low": close - 1, "close": close, "volume": 1000.0},
        index=days,
    )


@pytest.fixture
def server(monkeypatch):
    module = _load_mcpserver_module()
    assert module is not None
    monkeypatch.setattr(module, "_load_history", candles)
    return module


def read(answer: str) -> dict:
    body = json.loads(answer)
    return body.get("data", body) if "_openalgo_mcp_security" in body else body


@pytest.mark.parametrize(("symbol", "sign"), [("RISING", -1.0), ("FALLING", 1.0)])
def test_the_snapshots_legend_says_what_its_sign_means(server, symbol, sign):
    said = read(server.get_trend_snapshot(symbol, "NSE"))
    line, direction = said["indicators"]["supertrend"]
    assert direction == sign and (line < said["last_close"]) == (sign < 0)
    legend = said["legend"]["supertrend"]
    assert "-1 = uptrend, the line below the price" in legend and "+1 = downtrend" in legend


@pytest.mark.parametrize(("symbol", "trend", "last"), [("RISING", "up", "bullish"),
                                                       ("FALLING", "down", "bearish")])  # fmt: skip
def test_a_flip_up_is_bullish_and_a_flip_down_bearish(server, symbol, trend, last):
    said = read(server.detect_signals(symbol, "NSE", signal_type="supertrend_flip"))
    assert said["current"]["trend"] == trend and said["events"][-1]["signal"] == last
    close = candles(symbol)["close"]
    for event in said["events"]:  # each flip came in the move it is named after
        at = close.index.get_loc(pd.Timestamp(event["timestamp"]))
        assert (close.iloc[at] > close.iloc[at - 1]) == (event["signal"] == "bullish")
    assert {event["signal"] for event in said["events"]} == {"bullish", "bearish"}


@pytest.mark.parametrize(("condition", "lets"), [("supertrend_bullish", "RISING"),
                                                 ("supertrend_bearish", "FALLING")])  # fmt: skip
def test_the_filter_lets_the_right_ones_through(server, condition, lets):
    pairs = [{"symbol": name, "exchange": "NSE"} for name in LEGS]
    said = read(server.screen_instruments(pairs, condition=condition))
    assert [row["symbol"] for row in said["results"] if row["passed"]] == [lets]


def test_the_tools_that_give_the_bare_numbers_say_what_the_sign_means(server):
    for tool in (server.calculate_indicator, server.multi_timeframe_analysis):
        words = " ".join((tool.__doc__ or "").split())
        assert "-1 is an uptrend (the line below the price), +1 a downtrend" in words


def moves(monkeypatch, server, **returns) -> None:
    """Histories that move by these returns, from prices far apart, as a share and an index are."""
    start = {"SHARE": 1_200.0, "INDEX": 25_000.0}
    days = pd.date_range("2026-01-05", periods=len(returns["INDEX"]) + 1, freq="B")

    def history(symbol, *_args):
        path = start[symbol] * np.cumprod(np.concatenate([[1.0], 1 + returns[symbol]]))
        return pd.DataFrame({"close": path}, index=days)

    monkeypatch.setattr(server, "_load_history", history)


def test_a_beta_is_of_the_moves_in_percent_whatever_the_two_prices_are(server, monkeypatch):
    market = np.random.default_rng(5).normal(0, 0.01, 200)
    moves(monkeypatch, server, INDEX=market, SHARE=1.3 * market)
    got = read(server.correlation_beta("SHARE", "NSE", "INDEX", "NSE_INDEX", period=60))["metrics"]
    assert got["beta_rolling"] == pytest.approx(1.3, abs=0.001)
    assert got["correlation_rolling"] == got["pearson_full_sample"] == 1.0


def test_two_prices_that_both_rose_are_not_correlated_by_that(server, monkeypatch):
    rng = np.random.default_rng(11)
    drift, own, market = 0.004, rng.normal(0, 0.01, 250), rng.normal(0, 0.01, 250)
    moves(monkeypatch, server, INDEX=drift + market, SHARE=drift + own)
    got = read(server.correlation_beta("SHARE", "NSE", "INDEX", "NSE_INDEX", period=100))["metrics"]
    assert abs(got["pearson_full_sample"]) < 0.2  # of the prices it was above 0.9
    assert abs(got["beta_rolling"]) < 0.4


def test_an_index_that_did_not_move_gives_no_beta_and_no_error(server, monkeypatch):
    moves(monkeypatch, server, INDEX=np.zeros(40), SHARE=np.full(40, 0.01))
    got = read(server.correlation_beta("SHARE", "NSE", "INDEX", "NSE_INDEX"))["metrics"]
    assert got["beta_rolling"] is None and got["pearson_full_sample"] is None


def test_the_highest_and_the_lowest_of_the_last_bars_are_there(server):
    levels = read(server.get_support_resistance("RISING", "NSE", period=20))
    bars = candles("RISING").tail(20)
    assert levels["levels"]["highest_high"] == bars["high"].max()
    assert levels["levels"]["lowest_low"] == pytest.approx(bars["low"].min(), abs=0.0001)
    pivot = levels["levels"]["pivot_points"][0]
    last = bars.iloc[-1]
    assert pivot == pytest.approx((last["high"] + last["low"] + last["close"]) / 3, abs=0.0001)
    assert "the levels for the bar after it" in levels["legend"]["pivot_points"]


def test_a_tool_that_can_only_fail_is_not_offered():
    """E90: ``check_holiday`` posts to a route OpenAlgo does not have."""
    assert not policy.allows("check_holiday", {}) and policy.allows("get_timings", {})
