"""Volume in the last minutes against the session's usual (M10.2 type 4a) on its hand-typed
vectors (vectors/volume.json). The rule only: the engine, the words and the form come later."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from sudarshan.alerts.market import volume
from sudarshan.autologin.schedule import IST

VECTORS = json.loads((Path(__file__).parent / "vectors" / "volume.json").read_text("utf-8"))
#: 09:15:00 IST on 8 Dec 2026: the vectors count seconds from it.
T0 = int(datetime(2026, 12, 8, 9, 15, tzinfo=IST).timestamp() * 1000)


def ms(seconds: int) -> int:
    return T0 + seconds * 1000


def pairs(rows) -> tuple[volume.Sample, ...]:
    return tuple(volume.Sample(ms(at), vol) for at, vol in rows)


def ids(group: str):
    return [case["id"] for case in VECTORS[group]]


@pytest.mark.parametrize("case", VECTORS["day_volume"], ids=ids("day_volume"))
def test_the_day_volume_a_frame_carries(case):
    raw = case["vtt"]
    frame = {} if raw is None else {"vtt": float(raw) if isinstance(raw, str) else raw}
    assert volume.day_volume(frame) == case["volume"]


@pytest.mark.parametrize("case", VECTORS["keep"], ids=ids("keep"))
def test_the_pairs_kept(case):
    kept = volume.keep(pairs(case["samples"]), ms(case["at"]), case["volume"],
                       case["horizon_s"] * 1000)  # fmt: skip
    assert kept == pairs(case["kept"])


@pytest.mark.parametrize("case", VECTORS["judge"], ids=ids("judge"))
def test_the_last_minutes_against_the_sessions_usual(case):
    got = volume.judge(pairs(case["samples"]), ms(case["at"]), case["volume"], case["minutes"],
                       Decimal(case["times"]))  # fmt: skip
    if "waiting" in case:
        assert got == case["waiting"]
        return
    assert (got.value, got.up, got.usual) == (case["value"], case["up"], case["usual"])
    assert got.since == pairs([case["since"]])[0]
    assert (got.value >= got.up) is case["meets"]


def test_a_usual_counted_from_the_day_volume_itself_would_not_fire_j8():
    """J8: the open's first figure carries the pre-open auction's 5,00,000. A usual worked from
    the day volume since 0 (5,20,000 over two windows) is 26 times the one the rule counts, and
    the burst of 30,000 would never fire."""
    case = next(c for c in VECTORS["judge"] if c["id"] == "J8")
    got = volume.judge(pairs(case["samples"]), ms(case["at"]), case["volume"], 5, Decimal("3"))
    assert got.value >= got.up
    start = pairs(case["samples"])[-1]
    from_zero = Decimal(start.volume) * 5 * 60_000 / (start.at - T0)
    assert got.value < from_zero * 3


@pytest.mark.parametrize("case", VECTORS["snap"], ids=ids("snap"))
def test_what_the_form_shows_for_a_typed_multiple(case):
    assert volume.snap_times(case["typed"]) == case["shown"]


def test_a_day_of_ticks_keeps_a_few_hundred_pairs_for_an_hours_window():
    """Ten ticks a second for an hour and a half: one pair per 10 s, an hour's window at most."""
    kept: tuple[volume.Sample, ...] = ()
    day = 1000
    for tenth in range(10 * 5400):
        day += 7
        kept = volume.keep(kept, T0 + tenth * 100, day, 60 * 60_000)
    assert kept[0] == volume.Sample(T0, 1007)  # the session's first figure stays
    assert 360 <= len(kept) <= 363
    got = volume.judge(kept, T0 + 5400 * 1000, day + 7, 60, Decimal("1.5"))
    assert got == volume.WAITING_USUAL  # half an hour is not two hours behind the window's start
    steady = volume.judge(kept, T0 + 5400 * 1000, day + 7, 15, Decimal("1.5"))
    assert (steady.value, steady.usual, steady.up) == (63_000, 63_000, 94_500)  # 70 a second


def test_ranges():
    assert volume.in_range(Decimal("1.5")) and volume.in_range(Decimal(20))
    assert not volume.in_range(Decimal("1.4")) and not volume.in_range(Decimal("20.1"))
    assert volume.WINDOWS == (5, 15, 30, 60)
