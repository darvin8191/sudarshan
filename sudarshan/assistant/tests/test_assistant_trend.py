"""E87: which way the Supertrend points, in every answer of the connection that says it.

``ta.supertrend`` gives -1 while the trend is up (its line below the price) and +1 while it is down,
the opposite of what the sign reads like. The connector's tools had it reversed: on 31 Dec 2026 NIFTY
stood 330 points above its line and the answer's own legend called that "down"; a flip up came as
"bearish", and the filter for bullish instruments let the falling ones through. Prices are invented."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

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
