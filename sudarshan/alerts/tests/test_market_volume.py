"""Volume spikes (M10.2 type 4, kind volume): the rule on its hand-typed vectors
(vectors/volume.json), both ways. The engine's side is test_market_volume_alerts.py."""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pytest

from sudarshan.alerts.market import clock, volume
from sudarshan.autologin.schedule import IST

VECTORS = json.loads((Path(__file__).parent / "vectors" / "volume.json").read_text("utf-8"))


def ms(text: str) -> int:
    hour, minute, second = (int(part) for part in text.split(":"))
    return int(datetime(2026, 12, 8, hour, minute, second, tzinfo=IST).timestamp() * 1000)


OPENED = ms("09:15:00")


def frames(case) -> list[tuple[int, int]]:
    """The case's frames in order: those before the open, the steady run, then the rest."""
    out = [(ms(at), vol) for at, vol in case.get("before", ())]
    steady = case.get("steady")
    if steady:
        at, vol = ms(steady["from"] + ":59"), steady["first"]
        while at <= ms(steady["to"] + ":59"):
            vol += steady["per_minute"]
            out.append((at, vol))
            at += 60_000
    return out + [(ms(at), vol) for at, vol in case["frames"]]


def marks_of(case) -> volume.Marks | None:
    marks = None
    for at, vol in frames(case):
        marks = volume.keep(marks, at, vol, OPENED)
    return marks


def ids(group: str):
    return [case["id"] for case in VECTORS[group]]


@pytest.mark.parametrize("case", VECTORS["day_volume"], ids=ids("day_volume"))
def test_the_day_volume_a_frame_carries(case):
    raw = case["vtt"]
    frame = {} if raw is None else {"vtt": float(raw) if isinstance(raw, str) else raw}
    assert volume.day_volume(frame) == case["volume"]


@pytest.mark.parametrize("case", VECTORS["window"], ids=ids("window"))
def test_the_last_minutes_against_the_sessions_usual(case):
    got = volume.judge(marks_of(case), ms(case["at"]), case["minutes"], Decimal(case["times"]),
                       case["floor"])  # fmt: skip
    if "warming_until" in case:
        assert got == volume.Warming(ms(case["warming_until"]))
        return
    up = volume.NEVER if case["up"] == "never" else case["up"]
    assert got == volume.Judged(case["value"], up, case["usual"])
    assert (got.value >= got.up) is case["meets"]


def test_the_owners_vector_is_w2_and_a_wrong_start_of_the_window_would_miss_it():
    """W2: 47,000 - 31,000 = 16,000 reaches 3 x 5,000. A window counted from five whole minutes
    back (09:45:20: 30,000 traded by then, so 17,000) or from the last figure (12,000) is not
    the rule; nor is a usual of the day volume per five minutes since the open."""
    case = next(c for c in VECTORS["window"] if c["id"] == "W2")
    got = volume.judge(marks_of(case), ms(case["at"]), 5, Decimal("3"))
    assert (got.value, got.usual, got.up) == (16_000, 5_000, 15_000)
    assert got.value not in (17_000, 12_000)


def test_the_pre_open_auctions_volume_is_in_no_usual_w5():
    """W5 fires on a usual of 5,000. Counted from a day volume of 0 at the open the six windows
    would hold 80,000 more (a usual of 18,333) and 16,000 would never be 3 times it."""
    case = next(c for c in VECTORS["window"] if c["id"] == "W5")
    marks = marks_of(case)
    assert marks.since_at == ms("09:15:59")  # the 09:08 frame was never kept
    got = volume.judge(marks, ms(case["at"]), 5, Decimal("3"))
    assert got.usual == 5_000 and got.value >= got.up
    from_zero = Decimal(marks.starts[-5]) / volume.EARLIER
    assert got.value < from_zero * 3


def test_the_marks_start_again_after_a_pause_in_checking():
    case = next(c for c in VECTORS["window"] if c["id"] == "W2")
    marks = marks_of(case)
    before = (clock.Pause(ms("09:00:00"), ms("09:15:00"), "service"),)
    assert volume.after_pause(marks, before) is marks  # it ended at the first figure
    inside = (clock.Pause(ms("09:30:00"), ms("09:31:00")),)
    assert volume.after_pause(marks, inside) is None
    assert volume.after_pause(marks, (clock.Pause(ms("09:40:00")),)) is None  # still open
    again = volume.keep(None, ms("09:31:05"), 16_100, OPENED)
    assert volume.after_pause(again, inside) is again  # the new marks begin after it
    assert volume.judge(again, ms("09:31:05"), 5, Decimal("3")) == volume.Warming(ms("10:06:00"))


def test_a_days_ticks_keep_at_most_seven_hours_of_minutes():
    marks, day = None, 1000
    for second in range(0, 8 * 3600, 20):
        day += 7
        marks = volume.keep(marks, OPENED + second * 1000, day, OPENED)
    assert len(marks.starts) == volume.KEEP == 420
    got = volume.judge(marks, OPENED + (8 * 3600 - 20) * 1000, 60, Decimal("1.5"))
    assert (got.value, got.usual, got.up) == (1260, 1260, 1890)  # 21 a minute, the hour so far


def test_a_figure_of_an_earlier_minute_changes_nothing():
    marks = volume.keep(None, ms("09:20:10"), 500, OPENED)
    marks = volume.keep(marks, ms("09:21:10"), 700, OPENED)
    assert volume.keep(marks, ms("09:20:50"), 800, OPENED) is marks
    assert marks.starts == (500,) and (marks.since, marks.minute) == (ms("09:20:00") // 60_000,
                                                                       ms("09:21:00") // 60_000)  # fmt: skip


@pytest.mark.parametrize("case", VECTORS["average"], ids=ids("average"))
def test_the_mean_daily_volume_of_the_last_sessions(case):
    got = volume.average(case["volumes"], case["days"])
    assert got == (None if case["mean"] is None else (case["mean"], case["taken"]))


@pytest.mark.parametrize("case", VECTORS["day_edge"], ids=ids("day_edge"))
def test_the_day_volume_that_is_k_times_the_average(case):
    assert volume.day_edge(case["mean"], Decimal(case["times"])) == case["edge"]


@pytest.mark.parametrize("case", VECTORS["ratio"], ids=ids("ratio"))
def test_how_many_times_in_words(case):
    assert volume.ratio(case["value"], case["base"]) == case["text"]


@pytest.mark.parametrize("case", VECTORS["snap"], ids=ids("snap"))
def test_what_the_form_shows_for_a_typed_multiple(case):
    assert volume.snap_times(case["typed"]) == case["shown"]


def test_ranges():
    assert volume.in_range(Decimal("1.1")) and volume.in_range(Decimal(100))
    assert not volume.in_range(Decimal(1)) and not volume.in_range(Decimal("100.1"))
    assert volume.WINDOWS == (1, 5, 15, 30, 60) and volume.EARLIER == 6
