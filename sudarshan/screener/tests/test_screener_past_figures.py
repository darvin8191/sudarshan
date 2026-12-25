"""Weekly candles, the levels of earlier weeks, months and the 52 weeks, and average turnover on
their golden vectors (vectors/past_figures.json), the weeks against candles.weekly on made-up
histories; and the book (history/book.py) that puts past days in front of today's candle."""

from __future__ import annotations

import json
import random
import time
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

import numpy as np
import past_fakes as pf
import pytest
from past_fakes import ms

from sudarshan.alerts.market.sessions import day_key, epoch_ms, key_day
from sudarshan.screener import candles
from sudarshan.screener.history import basis, book, figures
from sudarshan.screener.history.book import Book, Clock, Today
from sudarshan.screener.history.days import Day
from sudarshan.screener.history.rows import EMPTY, OK, Read
from sudarshan.screener.types import (
    DAY,
    NO_DATA,
    OLD_SHARES,
    PAST_DAYS,
    WARMING,
    Candle,
    Series,
    Why,
)

VECTORS = json.loads((Path(__file__).parent / "vectors" / "past_figures.json").read_text("utf-8"))
KEY = "NSE_EQ|INE000A01010"
BOUNDARY = ms(2026, 12, 22, 10, 15)
WEEK_END = ms(2026, 12, 24, 15, 30)  # Friday 25 December is a holiday


def cases(group: str):
    return pytest.mark.parametrize(
        "case", VECTORS[group], ids=[case["id"] for case in VECTORS[group]]
    )


def candle(day, flags: int = 0) -> Candle:
    session, o, h, low, c, v = day
    at = key_day(session)
    return Candle(epoch_ms(at, 555), epoch_ms(at, 930), session, o, h, low, c, v, -1, 0, flags)


def series(days, forming=False) -> Series:
    return Series.of(DAY, [candle(day) for day in days], forming)


def mondays(days) -> np.ndarray:
    return np.array([figures.monday(day[0]) for day in days], dtype=np.int64)


# ---- the figures ------------------------------------------------------------------------------
@cases("weeks")
def test_weeks(case):
    days = case["days"]
    end = epoch_ms(key_day(days[-1][0]), 930)
    found = figures.weeks(series(days), mondays(days), end, 0)
    rows = [found.candle(i) for i in range(len(found))]
    assert [[c.session, c.o, c.h, c.low, c.c, c.v] for c in rows] == case["weeks"]
    assert not found.forming and all(not found.column(n).flags.writeable for n in ("o", "end"))
    # the same days on the Tuesday of a week that goes on to Thursday
    later = figures.weeks(series(days), mondays(days), end, end + 1)
    assert later.forming is bool(case["weeks"])


@cases("week")
def test_the_week_before(case):
    level_is(case, figures.previous_week, figures.LAST_WEEK)


@cases("month")
def test_the_month_before(case):
    level_is(case, figures.previous_month, figures.LAST_MONTH)


def level_is(case, span_of, name) -> None:
    days = series(case["days"])
    span = span_of(days, case["session"])
    if case["is"] is None:
        assert span == Why(NO_DATA, (name,))
    else:
        assert [figures.level(days, span, side) for side in ("high", "low", "close")] == case["is"]


@cases("year")
def test_the_52_weeks_before_today(case):
    found = figures.year_before(series(case["days"]), case["session"])
    assert found == (
        Why(NO_DATA, (figures.LAST_YEAR,)) if case["is"] is None else tuple(case["is"])
    )


@cases("turnover")
def test_the_average_turnover(case):
    days = series(case["days"])
    found = figures.average_turnover(days, len(days) - 1, case["n"])
    if case["is"] is None:
        assert found == Why(WARMING, (case["n"], len(days)))
    else:
        assert found == Fraction(case["is"])


@pytest.mark.parametrize("seed", range(12))
def test_weeks_are_the_ones_the_candle_builder_makes(seed):
    """candles.weekly, day after day in plain Python, against the arrays: every week but the
    first, which may have begun before the days held."""
    rng, day, days = random.Random(seed), date(2026, 12, 22), []
    while len(days) < 200:
        if rng.random() < (0.85 if day.weekday() < 5 else 0.05):
            low = rng.randint(100, 900)
            high = low + rng.randint(0, 50)
            days.insert(0, [day_key(day), rng.randint(low, high), high, low,
                            rng.randint(low, high), rng.randint(0, 999)])  # fmt: skip
        day -= timedelta(days=1)
    flags = [rng.choice((0, 0, 0, OLD_SHARES)) for _ in days]
    held = [candle(d, f) for d, f in zip(days, flags, strict=True)]
    found = figures.weeks(Series.of(DAY, held), mondays(days), held[-1].end, 0)
    expected = candles.weekly(held)[1:]
    assert [found.candle(i) for i in range(len(found))] == expected


# ---- the book ---------------------------------------------------------------------------------
def weekdays(last: int, count: int) -> list[int]:
    out, day = [], key_day(last)
    while len(out) < count:
        if day.weekday() < 5:
            out.insert(0, day_key(day))
        day -= timedelta(days=1)
    return out


def flat(sessions, close=10_000) -> tuple[Day, ...]:
    return tuple(Day(s, close, close + 50, close - 50, close, 1_000) for s in sessions)


def a_book(days=None, key=KEY, **read) -> Book:
    made = Book()
    made.on = True
    days = flat(weekdays(20261221, 300)) if days is None else days
    given = {"complete_to": days[-1].session if days else 0, **read}
    made.put(Read(key, "A", given.pop("state", OK), **given), days or None)
    return made


def today(**kw) -> Today:
    return Today(20261222, 20261221, BOUNDARY, WEEK_END, **kw)


TODAY = series([[20261222, 10_010, 10_100, 9_990, 10_080, 300]], forming=True)


def test_past_days_stand_in_front_of_todays_candle():
    days = flat(weekdays(20261221, 300))
    found = a_book(days).join(KEY, TODAY, today())
    assert len(found.days) == 301 and found.days.forming
    assert found.days.session.tolist() == [d.session for d in days] + [20261222]
    first, last = found.days.candle(299), found.days.candle(300)
    assert first == candle(days[-1])
    assert last == TODAY.candle(0)
    assert found.year == (10_050, 9_950), "today's own high is added by the engine"
    assert found.weeks.forming and found.weeks.candle(len(found.weeks) - 1) == Candle(
        ms(2026, 12, 21, 9, 15), WEEK_END, 20261221, 10_000, 10_100, 9_950, 10_080, 1_300, -1, 0, 0
    )
    assert not found.days.c.flags.writeable


def test_days_after_the_run_are_never_read():
    """In the evening the store already holds today's day: the run's own candle stands for it."""
    found = a_book(flat(weekdays(20261222, 300))).join(KEY, TODAY, today())
    assert found.days.session.tolist()[-2:] == [20261221, 20261222]
    assert found.days.candle(len(found.days) - 1) == TODAY.candle(0)


def test_a_share_that_has_not_traded_today_has_its_past_days_only():
    found = a_book().join(KEY, Series.of(DAY, []), today())
    assert int(found.days.session[-1]) == 20261221 and not found.days.forming
    assert int(found.weeks.end[-1]) == WEEK_END and found.weeks.forming


@pytest.mark.parametrize(
    ("made", "key", "now", "detail"),
    [
        (lambda: a_book(), "NSE_FO|1", today(), (book.KIND,)),
        (lambda: a_book(), "NSE_EQ|OTHER", today(), (book.UNREAD,)),
        (lambda: a_book((), state=EMPTY), KEY, today(), (book.NONE,)),
        (lambda: a_book((), state="failed"), KEY, today(), (book.UNREAD,)),
        (lambda: a_book(flat(weekdays(20261218, 300))), KEY, today(), (book.BEHIND, 20261218)),
        # a one for ten bonus this morning, in the exchange's previous close; a split in the open
        (lambda: a_book(), KEY, today(cp=9_090), (book.MOVED,)),
        (lambda: a_book(), KEY, today(opened=1_000), (book.OPENED,)),
        # listed for today: used only when the previous close and the open both agree
        (lambda: a_book(), KEY, today(events=(("split", 20261222),)), (book.LISTED,)),
        (lambda: a_book(), KEY, today(cp=10_000, events=(("bonus", 20261222),)), (book.LISTED,)),
        (lambda: a_book(), KEY, today(cp=10_000, opened=9_500, events=(("rights", 20261222),)),
         (book.LISTED,)),
        (lambda: a_book(usable_from=20261222, why=basis.SPLIT), KEY, today(), (book.APART, 20261222)),
        (lambda: a_book(flat(weekdays(20261130, 300)), complete_to=20261221), KEY, today(),
         (book.LONG_AGO, 20261130)),
    ],
    ids=["future", "unread", "none", "failed-first", "behind", "bonus", "split-open", "listed",
         "listed-cp", "listed-open", "all-before-a-split", "weeks-ago"],
)  # fmt: skip
def test_what_keeps_past_days_from_being_used(made, key, now, detail):
    assert made().join(key, TODAY, now) == Why(PAST_DAYS, detail)


def test_over_the_limit():
    made = a_book()
    made.over(["NSE_EQ|OTHER"], 300)
    assert made.left_out == 1
    assert made.join("NSE_EQ|OTHER", TODAY, today()) == Why(PAST_DAYS, (book.LIMIT, 300))


@pytest.mark.parametrize(
    "now",
    [
        today(cp=10_000, opened=10_030),
        today(cp=10_100),  # the official close, 1% from the last trade
        today(events=(("dividend", 20261222), ("split", 20261221), ("split", 20261223))),
        today(cp=10_000, opened=10_100, events=(("split", 20261222),)),  # read after the split
    ],
    ids=["usual", "official-close", "other-days", "adjusted-already"],
)
def test_an_ordinary_morning_uses_them(now):
    made = a_book()
    assert len(made.join(KEY, TODAY, now).days) == 301 and made.notes == {}


def test_a_price_on_another_footing_is_noted_once_and_stays_so_for_the_day():
    made = a_book()
    assert made.join(KEY, TODAY, today(cp=9_090)) == Why(PAST_DAYS, (book.MOVED,))
    assert made.notes == {KEY: (20261222, 9_090)}
    made.notes.clear()  # the reader kept it
    assert made.join(KEY, TODAY, today(cp=10_000)) == Why(PAST_DAYS, (book.MOVED,))
    assert made.notes == {}
    tomorrow = Today(20261223, 20261221, BOUNDARY, WEEK_END)
    assert not isinstance(made.join(KEY, TODAY, tomorrow), Why)


def test_an_index_moves_as_it_likes():
    key = "NSE_INDEX|India VIX"
    found = a_book(key=key).join(key, TODAY, today(cp=5_000, opened=20_000))
    assert len(found.days) == 301


def test_only_the_days_since_a_split_and_whose_volumes():
    sessions = weekdays(20261221, 300)
    made = a_book(usable_from=sessions[-20], why=basis.JUMP, old_shares_to=sessions[-10])
    found = made.join(KEY, TODAY, today())
    assert len(found.days) == 21 and int(found.days.session[0]) == sessions[-20]
    flagged = (found.days.flags & OLD_SHARES).astype(bool)
    assert found.days.session[flagged].tolist() == sessions[-20:-9]
    assert found.year == Why(NO_DATA, (figures.LAST_YEAR,))
    # the read changes alone: tonight's answer moved nothing but the note
    made.put(made.reads()[KEY].with_(usable_from=None, old_shares_to=None))
    again = made.join(KEY, TODAY, today())
    assert len(again.days) == 301 and not again.days.flags.any()


def test_the_book_lets_go():
    made = a_book()
    made.join(KEY, TODAY, today(cp=9_000))
    made.drop([KEY, "NSE_EQ|OTHER"])
    assert (len(made), dict(made.reads()), made.notes) == (0, {}, {})
    made = a_book()
    made.clear()
    assert (len(made), dict(made.reads()), made.on) == (0, {}, True)
    assert made.sessions(KEY) == []


def test_every_past_day_starts_at_the_same_minute_in_a_share_and_the_index(tmp_path):
    clock = Clock()
    for session in pf.sessions(pf.calendar_at(tmp_path), 20240605, 20261222):
        assert clock.start(session) == epoch_ms(key_day(session), 555)
        assert clock.monday(session) == figures.monday(session)


def test_a_slice_of_instruments_stays_far_under_what_the_loop_allows():
    """25 instruments with 620 days each, joined with today's candle: the runs' slice, in the
    thread's own time (another program on the machine does not count), the best of five."""
    made = Book()
    made.on = True
    sessions = weekdays(20261221, book.KEEP_SESSIONS)
    keys = [f"NSE_EQ|INE{n:03d}A01010" for n in range(25)]
    for key in keys:
        made.put(Read(key, key, OK, complete_to=20261221), flat(sessions))
    took = []
    for _ in range(5):
        began = time.thread_time()
        for key in keys:
            assert len(made.join(key, TODAY, today(cp=10_000, opened=10_010)).days) == 621
        took.append(time.thread_time() - began)
    assert min(took) < 0.015, took
