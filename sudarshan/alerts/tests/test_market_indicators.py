"""EMA and RSI (M10.2 type 3) on their golden vectors (vectors/indicators.json), and against the
definitions written out a second way, in exact fractions."""

from __future__ import annotations

import json
import random
from fractions import Fraction
from pathlib import Path

import pytest

from sudarshan.alerts.market import indicators

VECTORS = json.loads((Path(__file__).parent / "vectors" / "indicators.json").read_text("utf-8"))


def ids(group: str):
    return [case["id"] for case in VECTORS[group]]


def after_each(rule, closes, length) -> list[float]:
    """The figure after each close, from the first one that has it."""
    found = [rule(closes[:n], length) for n in range(1, len(closes) + 1)]
    return [value for value in found if value is not None]


@pytest.mark.parametrize("case", VECTORS["ema"], ids=ids("ema"))
def test_ema_vector(case):
    got = after_each(indicators.ema, case["closes"], case["length"])
    assert [round(value, case["places"]) for value in got] == case["values"]


@pytest.mark.parametrize("case", VECTORS["rsi"], ids=ids("rsi"))
def test_rsi_vector(case):
    got = after_each(indicators.rsi, case["closes"], case["length"])
    assert [round(state.value, case["places"]) for state in got] == case["values"]


def walk(seed: int, count: int) -> list[int]:
    """Closes in paise around 1,400.00, in ticks of 0.05."""
    rng, price, out = random.Random(seed), 140_000, []
    for _ in range(count):
        price += 5 * rng.randint(-60, 60)
        out.append(price)
    return out


def exact_ema(closes, n: int) -> Fraction:
    """The definition as one sum: each close after the seed weighted a (1 - a)^age."""
    a, late = Fraction(2, n + 1), closes[n:]
    seed = Fraction(sum(closes[:n]), n) * (1 - a) ** len(late)
    return seed + sum(a * (1 - a) ** (len(late) - 1 - i) * c for i, c in enumerate(late))


def exact_rsi(closes, n: int) -> Fraction:
    moves = [Fraction(b - a) for a, b in zip(closes, closes[1:], strict=False)]
    sides = []
    for side in ([max(m, 0) for m in moves], [max(-m, 0) for m in moves]):
        average = sum(side[:n]) / n
        for move in side[n:]:
            average = (average * (n - 1) + move) / n
        sides.append(average)
    rise, fall = sides
    return Fraction(100) if fall == 0 else 100 - 100 / (1 + rise / fall)


@pytest.mark.parametrize("seed, count", [(1, 60), (2, 131), (3, 240)])
def test_both_agree_with_the_definitions_in_exact_fractions(seed, count):
    closes = walk(seed, count)
    for n in (2, 9, 20, 50):
        assert abs(indicators.ema(closes, n) - float(exact_ema(closes, n))) < 1e-6
    for n in (2, 7, 14):
        assert abs(indicators.rsi(closes, n).value - float(exact_rsi(closes, n))) < 1e-9


def test_one_candle_at_a_time_is_the_same_as_the_whole_run():
    """The engine keeps the figure behind the forming candle and moves it by one close a tick."""
    closes = walk(4, 300)
    for n in (9, 21):
        behind = indicators.ema(closes[:-1], n)
        assert indicators.ema_next(behind, closes[-1], n) == indicators.ema(closes, n)
    behind = indicators.rsi(closes[:-1], 14)
    assert indicators.rsi_next(behind, closes[-1], 14) == indicators.rsi(closes, 14)


@pytest.mark.parametrize("n", [9, 20, 50, 200])
def test_the_candles_asked_for_leave_almost_nothing_of_the_seed(n):
    """A chart starts years earlier: on the last ``ema_need`` candles alone the EMA is within
    0.05% of the seed's own error, and a seed is a few percent off at most."""
    closes = walk(5, 3000)
    long, short = indicators.ema(closes, n), indicators.ema(closes[-indicators.ema_need(n) :], n)
    seed = closes[-indicators.ema_need(n) :][:n]
    then = indicators.ema(closes[: len(closes) - indicators.ema_need(n) + n], n)
    assert abs(long - short) <= abs(sum(seed) / n - then) * 0.0005 + 1e-6


def test_the_candles_asked_for_an_rsi_bring_it_within_a_hundredth():
    closes = walk(6, 3000)
    for n in (7, 14, 21):
        whole = indicators.rsi(closes, n).value
        assert abs(whole - indicators.rsi(closes[-indicators.rsi_need(n) :], n).value) < 0.01
