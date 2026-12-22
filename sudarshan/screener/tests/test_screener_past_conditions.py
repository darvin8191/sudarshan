"""Conditions on the days before today (M9.1 D4), as a run judges them: the live source, the book, the
engine and the words together, on hand-worked days (vectors/past_conditions.json); the daily
indicators on the market alerts' own cases; and what a run of 250 shares with 620 days each costs
the loop."""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import numpy as np
import past_fakes as pf
import pytest
from past_fakes import ms
from test_screener_past_figures import series, weekdays

from sudarshan.screener import candles, config, library, runs, runtime, spec, words
from sudarshan.screener.history import live
from sudarshan.screener.history.book import KEEP_SESSIONS, Book
from sudarshan.screener.history.days import Day
from sudarshan.screener.history.rows import OK, Read
from sudarshan.screener.runs import Member
from sudarshan.screener.types import DAY, HIT, MINUTE_TFS, NOT_CHECKED, Candle, Series

HERE = Path(__file__).parent
VECTORS = json.loads((HERE / "vectors" / "past_conditions.json").read_text("utf-8"))
ALERTS = HERE.parents[1] / "alerts" / "tests" / "vectors" / "indicators.json"
SHARE = Member("NSE_EQ|INE000A01010", "SHARE000", "NSE", "NSE_EQ", False)
INDEX = Member("NSE_INDEX|Nifty 50", "NIFTY", "NSE_INDEX", "NSE_INDEX", False)
SESSION = 20261222
MORNING = ms(2026, 12, 22, 10, 15)
CLOSE = ms(2026, 12, 22, 15, 30)
TODAY = [SESSION, 13_600, 13_800, 13_550, 13_700, 9_000]


def cases(group: str):
    return pytest.mark.parametrize(
        "case", VECTORS[group], ids=[case["id"] for case in VECTORS[group]]
    )


def climbing(last: int = 20261221) -> tuple[Day, ...]:
    """99.00 on Friday 30 October, a rupee more each weekday (the vectors' own words)."""
    out = []
    for n, session in enumerate(s for s in weekdays(last, 200) if s >= 20261030):
        close = 9_900 + 100 * n
        out.append(Day(session, close - 50, close + 100, close - 100, close, 1_000 * (n + 1)))
    return tuple(out)


@pytest.fixture
def source(tmp_path, monkeypatch):
    """The live source on 22 December 2026, today's candles made up instead of read from bars."""
    calendar = pf.calendar_at(tmp_path)
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    made = runtime.LiveSource(None, None, None, settings, lambda: MORNING, calendar)
    monkeypatch.setattr(made, "_restore", lambda now: None)
    monkeypatch.setattr(made, "_restore_pauses", lambda now: None)
    made.new_day(MORNING)
    made.today_is, made.book = {}, Book()
    made.book.on = True
    made.past = lambda: made.book if made.book.on else None

    def read(bars, key, tf, market, boundary):
        rows = made.today_is.get(key, [TODAY])
        if tf in MINUTE_TFS:
            start = boundary - tf * 60_000
            return Series.of(tf, [Candle(start, boundary, SESSION, *rows[0][1:], -1, 0, 0)])
        forming = boundary < CLOSE
        return series(rows, forming=forming)

    monkeypatch.setattr(candles, "read", read)
    monkeypatch.setattr(runtime.candles, "read", read)
    return made


def follow(source, *members: Member, cp: int | None = 13_500) -> None:
    source._universes = {"fno_stocks": list(members)}
    for member in members:
        source._last[member.key] = {"ltp": 137.0, **({"cp": cp / 100} if cp else {})}


def plan_of(operand: dict, run: dict | None = None):
    line = {"id": "c1", "on": True, "left": operand, "op": "gte", "right": {"num": "0"}}
    stored = {"schema": 1, "name": "A line", "universe": {"kind": "fno_stocks"},
              "run": run or {"on": "close", "tf": 15}, "where": {"all": [line]}}  # fmt: skip
    return spec.compile_plan(spec.check(stored))


def judged(source, plan, boundary=MORNING, members=(SHARE,)):
    ctx = source.context(boundary, SESSION)
    return asyncio.run(runs.evaluate(plan, list(members), source, ctx))


def hold(source, given: dict) -> int | None:
    """Fill the book as a case says; the exchange's previous close it gives."""
    given = dict(given)
    source.book.on = not given.pop("off", False)
    cp, days = given.pop("cp", 13_500), climbing(given.pop("until", 20261221))
    if not given.pop("unread", False) and source.book.on:
        read = {"complete_to": 20261221, **given}
        source.book.put(Read(SHARE.key, SHARE.symbol, OK, **read), days)
    return cp


@cases("values")
def test_what_a_condition_reads_from_the_days_before_today(source, case):
    follow(source, SHARE, cp=hold(source, {}))
    (found,) = judged(source, plan_of(case["operand"]))
    assert found.outcome.kind == HIT, words.not_checked_words(found.outcome.why)
    assert found.outcome.values["c1"]["l"] == case["shown"]


@cases("unmoved")
def test_what_a_split_leaves_as_it_was(source, case):
    follow(source, SHARE, cp=hold(source, case["given"]))
    (found,) = judged(source, plan_of(case["operand"]))
    assert found.outcome.kind == HIT, words.not_checked_words(found.outcome.why)
    assert found.outcome.values["c1"]["l"] == case["shown"]


@cases("reasons")
def test_what_an_instrument_says_when_it_cannot_be_judged(source, case):
    follow(source, SHARE, cp=hold(source, case["given"]))
    (found,) = judged(source, plan_of(case["operand"]))
    assert found.outcome.kind == NOT_CHECKED
    assert words.not_checked_words(found.outcome.why) == case["reason"]


def test_a_forming_day_and_week_are_marked_and_a_closed_day_is_not(source):
    follow(source, SHARE, cp=hold(source, {}))
    week = plan_of({"field": "close", "tf": "W"})
    day = plan_of({"ind": "sma", "p": {"length": 5}, "tf": "D"})
    assert judged(source, day)[0].outcome.forming and judged(source, week)[0].outcome.forming
    closed = plan_of({"ind": "sma", "p": {"length": 5}, "tf": "D"}, {"on": "after_close"})
    assert not judged(source, closed, CLOSE)[0].outcome.forming
    assert judged(source, week, CLOSE)[0].outcome.forming, "the week goes on to Thursday"


def test_the_52_weeks_are_widened_by_today(source):
    days = tuple(Day(s, 100_00, 150_00 if s == 20260611 else 101_00, 90_00, 100_00, 10)
                 for s in weekdays(20261221, 300))  # fmt: skip
    source.book.put(Read(SHARE.key, "A", OK, complete_to=20261221), days)
    follow(source, SHARE, cp=100_00)
    source.today_is[SHARE.key] = [[SESSION, 100_00, 160_00, 85_00, 100_00, 5]]
    high, low = plan_of({"field": "year_high"}), plan_of({"field": "year_low"})
    assert judged(source, high)[0].outcome.values["c1"]["l"] == "160.00"
    assert judged(source, low)[0].outcome.values["c1"]["l"] == "85.00"
    source.today_is[SHARE.key] = [[SESSION, 100_00, 101_00, 99_00, 100_00, 5]]
    assert judged(source, high)[0].outcome.values["c1"]["l"] == "150.00"


def test_relative_strength_over_days_reads_the_indexs_past_days(source):
    """The share rose from 125 (ten days ago) to 137, the index stood still: 9.6% ahead."""
    follow(source, SHARE, cp=hold(source, {}))
    source._universes["bench:NIFTY"] = [INDEX]
    source.today_is[INDEX.key] = [[SESSION, 100, 100, 100, 100, 0]]
    strength = plan_of({"ind": "rs", "p": {"index": "NIFTY50", "n": 10}, "tf": "D"})
    assert judged(source, strength)[0].outcome.kind == NOT_CHECKED, "the index has no days yet"
    source.book.put(Read(INDEX.key, "NIFTY", OK, complete_to=20261221),
                    tuple(Day(s, 100, 100, 100, 100, 0) for s in weekdays(20261221, 30)))  # fmt: skip
    # ten candles before today's is Tuesday 8 December, which closed at 126
    assert judged(source, strength)[0].outcome.values["c1"]["l"] == "8.7302"


def test_a_screen_that_reads_only_today_asks_nothing_of_the_book(source):
    """Whatever the book holds or lacks, a screen without past days is judged as before."""
    follow(source, SHARE)
    source.book.join = lambda *a, **k: pytest.fail("the book was asked")
    for operand in ({"field": "close", "tf": 15}, {"field": "close", "tf": "D"},
                    {"field": "gap_pct"}, {"field": "prev_close"}):  # fmt: skip
        assert not live.reads_past(plan_of(operand))
        assert judged(source, plan_of(operand))[0].outcome.kind == HIT


def test_a_split_noticed_by_a_run_is_noted_for_the_reader(source):
    hold(source, {})
    follow(source, SHARE, cp=6_750)
    judged(source, plan_of({"field": "prev_day_high"}))
    assert source.book.notes == {SHARE.key: (SESSION, 6_750)}


# ---- the daily indicators, on the alerts' own cases -------------------------------------------
def closes(values) -> Series:
    """Day candles of these closes, in the unit the case has (no paise: 1e-9 is its precision)."""
    sessions = weekdays(20261221, max(1, len(values)))[: len(values)]
    made = series([[s, 1, 1, 1, 1, 1] for s in sessions])
    held = np.array(values, dtype=np.float64)
    object.__setattr__(made, "c", held)
    return made


@cases("rsi")
def test_rsi_over_days_is_the_alerts_rsi(case):
    found = library.compute("rsi", {"length": case["length"]}, closes(case["closes"]))["value"]
    ready = found[case["length"] :]
    assert [round(float(v), case["places"]) for v in ready] == case["values"]


@cases("ema")
def test_ema_over_days_is_the_alerts_ema_once_it_is_ready(case):
    """The alerts seed an EMA with a simple average, the screener's library with the first close.
    A screen reads one after three lengths of candles (catalog: its warm-up), where the two agree
    to the case's own places; before that it is "warming up", never a value."""
    n = case["length"]
    params = {"length": n, "source": "close"}
    found = library.compute("ema", params, closes(case["closes"]))["value"]
    ready = 3 * n - 1
    ours = [round(float(v), case["places"]) for v in found[ready:]]
    assert ours == case["values"][ready - (n - 1) :]


def test_a_case_is_long_enough_to_say_so():
    assert any(len(case["closes"]) >= 3 * case["length"] for case in VECTORS["ema"])


@pytest.mark.skipif(not ALERTS.is_file(), reason="the alerts' indicators are not in this branch")
def test_the_two_services_hold_the_same_cases():
    theirs = json.loads(ALERTS.read_text("utf-8"))
    for group in ("ema", "rsi"):
        assert VECTORS[group] == theirs[group]


# ---- what it costs the loop -------------------------------------------------------------------
def test_a_run_of_250_shares_with_620_days_never_holds_the_loop_for_50_ms(source):
    """Six lines over days and weeks on every F&O share, all of them matching: the longest stretch
    of the loop's own work between two slices (its thread's time, so another program on the
    machine does not count), the best of three runs."""
    members = [
        Member(f"NSE_EQ|INE{n:03d}A01010", f"S{n}", "NSE", "NSE_EQ", False) for n in range(250)
    ]
    sessions = weekdays(20261221, KEEP_SESSIONS)
    days = tuple(
        Day(s, 13_500 + n % 7, 13_600 + n % 11, 13_400, 13_500 + n % 5, 1_000 + n)
        for n, s in enumerate(sessions)
    )
    for member in members:
        source.book.put(Read(member.key, member.symbol, OK, complete_to=20261221), days)
    follow(source, *members)
    lines = [
        {"ind": "ema", "p": {"length": 200}, "tf": "D"}, {"ind": "sma", "p": {"length": 50}, "tf": "D"},
        {"ind": "rsi", "p": {"length": 14}, "tf": "D"}, {"ind": "sma", "p": {"length": 10}, "tf": "W"},
        {"field": "year_high"}, {"field": "prev_month_low"},
    ]  # fmt: skip
    where = [{"id": f"c{n}", "on": True, "left": op, "op": "gte", "right": {"num": "0"}}
             for n, op in enumerate(lines)]  # fmt: skip
    plan = spec.compile_plan(spec.check({
        "schema": 1, "name": "Six lines", "universe": {"kind": "fno_stocks"},
        "run": {"on": "close", "tf": 15}, "where": {"all": where},
    }))  # fmt: skip

    async def longest() -> float:
        gaps, last = [], time.thread_time()

        def mark():
            nonlocal last
            now = time.thread_time()
            gaps.append(now - last)
            last = now

        ctx = source.context(MORNING, SESSION)
        found = await runs.evaluate(plan, members, source, ctx, yielder=mark)
        mark()
        assert all(item.outcome.kind == HIT for item in found)
        return max(gaps)

    asyncio.run(longest())  # the library's first call compiles nothing, but imports
    took = min(asyncio.run(longest()) for _ in range(3))
    assert took < 0.05, f"a slice of 25 shares held the loop for {took * 1000:.0f} ms"


def test_day_series_columns_are_the_engines(source):
    follow(source, SHARE, cp=hold(source, {}))
    plan = plan_of({"field": "prev_day_high"})
    subject = source.subject(SHARE, plan, MORNING)
    days = subject.series[DAY]
    assert len(days) == 38 and days.forming and int(days.session[-1]) == SESSION
    assert {len(days.column(name)) for name in ("start", "end", "o", "h", "l", "c", "v", "oi",
                                                "atp", "flags")} == {38}  # fmt: skip
    assert int(days.end[-2]) < int(days.start[-1])
