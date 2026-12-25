"""What the price feed's previous close names, on the cases the phone runs too (v0.26.0).

``sudarshan/tests/previous_close_vectors.json``: ``frames`` with a ``close_of`` say which trading
day's close a tick's ``cp`` is, and ``periods.cp_close`` must name the same day. A frame without
one is a frame the tick's own time cannot settle (the field has moved on to the session's own
close, or the share has not traded today): the phone holds what it saw in the session and reads
the daily candles, which ``cp_close`` has no need of, since it never measures from such a tick.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.journal import periods
from sudarshan.journal.schedule import JournalSchedule

VECTORS = Path(__file__).resolve().parents[2] / "tests" / "previous_close_vectors.json"
FRAMES = [
    frame
    for frame in json.loads(VECTORS.read_text(encoding="utf-8"))["frames"]
    if frame["close_of"] is not None
]


@pytest.fixture
def plan(tmp_path):
    path = tmp_path / "holidays.txt"
    path.write_text("")  # no holiday between 14 and 21 December in the cases
    return JournalSchedule(TradingCalendar(path), SimpleNamespace(eod_after_min=15))


def test_the_cases_cover_the_session_the_evening_and_the_next_morning():
    assert len(FRAMES) >= 8
    assert {frame["open"] for frame in FRAMES} == {True, False, None}


@pytest.mark.parametrize("frame", FRAMES, ids=lambda frame: frame["name"])
def test_cp_names_the_day_the_phone_measures_from(plan, frame):
    tick = {"ltp": frame["level"], "ltt": frame["traded_at"], "cp": frame["prev_close"]}
    day = int(frame["close_of"].replace("-", ""))
    assert periods.cp_close(plan, tick) == (day, periods.price_u(frame["prev_close"]))
