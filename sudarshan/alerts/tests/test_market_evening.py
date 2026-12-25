"""MCX and currency (M10.2, market/evening.py): their sessions on golden vectors, the refusal the
owner reads, and that nothing is judged on them while the feed closes at 15:55."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import pytest
from candles_fakes import at

from sudarshan.alerts.market import evening, groups, sessions, spec
from sudarshan.autologin.schedule import IST, minutes, usual_on
from sudarshan.feed.config import DEFAULT_WINDOW

VECTORS = json.loads((Path(__file__).parent / "vectors" / "not_covered.json").read_text("utf-8"))
GOLD = {"instrument_key": "MCX_FO|466583", "symbol": "GOLD05FEB27FUT", "exchange": "MCX",
        "tick_size": "1", "expiry": "2027-02-05"}  # fmt: skip
DOLLAR = {"instrument_key": "NCD_FO|1234", "symbol": "USDINR29DEC26FUT", "exchange": "CDS",
          "tick_size": "0.0025", "expiry": "2026-12-29"}  # fmt: skip


@pytest.mark.parametrize("case", VECTORS["hours"], ids=[v["why"] for v in VECTORS["hours"]])
def test_a_session_vector(case):
    day = date.fromisoformat(case["day"])
    found = evening.session(case["segment"], day, trading_day=True, group=case.get("group"),
                            evening_only=case.get("evening_only", False))  # fmt: skip
    if case["hours"] is None:
        assert found is None
        return
    told = [f"{datetime.fromtimestamp(ms / 1000, IST):%Y-%m-%d %H:%M}"
            for ms in (found.start, found.end)]  # fmt: skip
    assert told == [f"{case['day']} {clock}" for clock in case["hours"]]
    assert (found.segment, found.key) == (case["segment"], sessions.day_key(day))
    assert (found.auction_until, found.close_until) == (None, None)
    assert evening.session(case["segment"], day, trading_day=False) is None


@pytest.mark.parametrize("case", VECTORS["refusals"], ids=[v["exchange"] for v in VECTORS["refusals"]])  # fmt: skip
def test_what_the_owner_reads_for_an_exchange_alerts_do_not_follow(case):
    assert evening.refusal(case["exchange"]) == case["words"]


@pytest.mark.parametrize("instrument", [GOLD, DOLLAR], ids=["gold", "dollar"])
def test_an_alert_there_is_refused_with_the_cause_and_what_works_now(instrument):
    with pytest.raises(spec.SpecError) as refused:
        spec.check(instrument | {"kind": "price", "params": {"op": "crosses", "level": "85"}},
                   at(10, 0))  # fmt: skip
    assert refused.value.field == "instrument"
    assert refused.value.message == evening.refusal(instrument["exchange"])


def test_the_words_say_the_tables_hours_and_the_feeds():
    """The times in the sentence are the tables' own: this fails on the day one of them moves."""
    day = date(2026, 12, 23)
    open_, close = DEFAULT_WINDOW.split("-")
    window = (minutes(open_), minutes(close))
    _, feed = usual_on(day, window, window)
    said = evening.REFUSAL[evening.MCX]
    for minute in (feed, evening.SUMMER_CLOSE, evening.WINTER_CLOSE):
        assert f"{minute // 60:02d}:{minute % 60:02d}" in said
    said = evening.REFUSAL["currency"]
    for minute in (feed, evening.RUPEE_CLOSE):
        assert f"{minute // 60:02d}:{minute % 60:02d}" in said


def test_nothing_is_judged_on_them_yet():
    """Not in the table the gate, the candles and "today" read, on any day."""
    for segment in (evening.MCX, *evening.CURRENCY):
        assert segment not in sessions.SEGMENTS
        assert sessions.session(segment, date(2026, 12, 23), trading_day=True) is None


def test_a_list_leaves_their_contracts_out_and_says_why():
    why = [groups.why_left("move", key) for key in ("MCX_FO|466583", "NCD_FO|1234")]
    assert groups.left_out_words([], why) == (
        "MCX and currency contracts trade after the price feed closes and are left out: 2.",)  # fmt: skip
