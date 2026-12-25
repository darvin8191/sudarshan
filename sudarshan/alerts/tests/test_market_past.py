"""The candles before now (M10.2 types 3 and 2b; market/past.py): the history's rows on the
engine's own grid, what is refused, and the closes the engine reads across the read, the ticks
and a pause."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from candles_fakes import BEFORE, DAY, at, day_row, minute_rows, read, row, weekdays_before

from sudarshan.alerts.market import clock, past, sessions

KEY = "NSE_EQ|INE155A01022"


def market(now: int, pauses=()) -> clock.Market:
    return clock.Market(sessions.day_key(DAY), sessions.sessions_of(DAY, trading_day=True),
                        sessions.day_key(BEFORE), feed=clock.Feed("connected", True, now),
                        pauses=tuple(pauses))  # fmt: skip


def grid():
    return sessions.sessions_of(DAY, trading_day=True)["NSE_EQ"]


# ---- the rows ----------------------------------------------------------------------------------


def test_the_sessions_before_today_oldest_first_in_paise():
    got = read(list(reversed(minute_rows(15, [100.05, 101, 102.5]))), minutes=15)
    assert [bar.close for bar in got.bars] == [10005, 10100, 10250]
    assert got.bars[-1].start == at(15, 15, day=BEFORE)
    assert (got.session, got.forming, got.eve) == (20261208, None, 10250)
    assert got.open_start == at(9, 15)


def test_the_candle_forming_at_the_read_gives_only_its_last_price():
    rows = minute_rows(15, [100, 101]) + [row(at(9, 15), 102), row(at(9, 30), 103)]
    got = read(rows, minutes=15, now=at(9, 41))
    assert [bar.close for bar in got.bars] == [10000, 10100, 10200]
    assert (got.forming, got.open_start) == (10300, at(9, 30))


def test_the_hours_last_candle_is_a_short_one():
    rows = [row(at(14, 15, day=BEFORE), 100), row(at(15, 15, day=BEFORE), 101)]
    assert [bar.start for bar in read(rows, minutes=60).bars] == [r["timestamp"] * 1000 for r in rows]


def test_a_price_after_the_close_closes_that_days_last_candle():
    """The closing auction's print and an index's closing value, as the engine closes today's."""
    rows = minute_rows(15, [100, 101]) + [row(at(15, 30, day=BEFORE), 101.4, 101.4, 101.4)]
    got = read(rows, minutes=15)
    assert [(bar.high, bar.close) for bar in got.bars] == [(10000, 10000), (10140, 10140)]
    assert got.eve == 10140


def test_the_pre_open_and_a_candle_without_a_trade_are_left_out():
    rows = [row(at(9, 0, day=BEFORE), 90), *minute_rows(15, [100, 101])]
    rows.insert(1, row(at(14, 45, day=BEFORE), 99, volume=0))
    assert [bar.close for bar in read(rows, minutes=15).bars] == [10000, 10100]
    index = [dict(r, volume=0) for r in minute_rows(15, [100, 101], segment="NSE_INDEX")]
    assert len(read(index, minutes=15, segment="NSE_INDEX").bars) == 2  # an index has none


def test_day_candles_are_the_complete_sessions():
    days = weekdays_before(DAY, 3)
    rows = [day_row(day, 100 + n, 110 + n, 90 + n) for n, day in enumerate(days)]
    got = read([*rows, day_row(DAY, 105)], minutes=0)
    assert [(bar.high, bar.low, bar.close) for bar in got.bars] == [
        (11000, 9000, 10000), (11100, 9100, 10100), (11200, 9200, 10200)]  # fmt: skip
    assert past._day(got.bars[-1].start) == BEFORE and got.eve == 10200


@pytest.mark.parametrize("rows, why", [
    (None, "unexpected shape"),
    ([], "no earlier session"),
    ([row(at(9, 15), 100)], "no earlier session"),  # only today's: the earlier part was lost
    ([{"close": 5}], "no date"),
    ([row(at(15, 15, day=BEFORE), 100) | {"close": None}], "no price"),
    ([row(at(15, 15, day=BEFORE), 100) | {"high": float("nan")}], "no price"),
    ([row(at(15, 0, day=BEFORE) + 300_000, 100)], "do not start where the market's do"),
    (minute_rows(15, [100, 101], last_day=date(2026, 12, 4)), "last session's candles are not"),
])  # fmt: skip
def test_rows_that_cannot_give_whole_candles_are_refused(rows, why):
    with pytest.raises(past.Unreadable, match=why):
        read(rows, minutes=15)


def test_a_special_session_is_taken_on_its_own_minutes():
    """Sunday 8 Nov 2026 (Muhurat, 14:05-15:40) is Monday's session before; its candles may be
    counted from another minute than ours, and are candles all the same."""
    sunday, monday = date(2026, 11, 8), date(2026, 11, 9)
    window_of = {sunday: (14 * 60 + 5, 15 * 60 + 40)}.get
    rows = [row(at(14, 15, day=sunday), 100), row(at(14, 30, day=sunday), 101)]
    got = read(rows, minutes=15, today=monday, previous=sunday, window_of=window_of,
               segment="NSE_FO")  # fmt: skip
    assert [bar.close for bar in got.bars] == [10100]  # 14:15 is before that day's 14:20 start


def test_a_run_starts_again_after_a_hole_or_a_split_not_in_the_history():
    old = minute_rows(60, [200] * 7, last_day=date(2026, 11, 20))
    new = minute_rows(60, [100, 101, 102])
    for rows, segment in ((old + new, "NSE_EQ"), (old + new, "NSE_FO")):
        got = read(rows, minutes=60, segment=segment)
        assert [bar.close for bar in got.bars] == [10000, 10100, 10200] and got.short
    split = minute_rows(60, [200] * 7, last_day=date(2026, 12, 4)) + minute_rows(60, [100] * 7)
    assert len(read(split, minutes=60).bars) == 7 and read(split, minutes=60).short
    kept = read(split, minutes=60, segment="NSE_FO")
    assert len(kept.bars) == 14  # an option halves in a day: no split


def test_short_only_when_the_instrument_has_no_earlier_candle():
    rows = minute_rows(60, [100] * 14)
    first = DAY - timedelta(days=30)
    assert read(rows, minutes=60, asked=first).short
    assert not read(rows, minutes=60, asked=DAY - timedelta(days=8)).short


@pytest.mark.parametrize("minutes, count, least", [(5, 1000, 14), (15, 1000, 40), (60, 1000, 143),
                                                   (0, 1000, 1000), (15, 140, 6)])  # fmt: skip
def test_a_read_asks_far_enough_back(minutes, count, least):
    """Enough calendar days for the sessions, at about 248 a year."""
    assert past.days_back(minutes, count) * 248 / 365 >= least


# ---- the closes across the read, the ticks and a pause ------------------------------------------


def held(now: int, rows, **more) -> past.Past:
    found = past.Past()
    found.follow(KEY, frozenset({15}))
    found.give(KEY, 15, read(rows, minutes=15, now=now), **more)
    return found


def test_the_ticks_make_the_candles_after_the_read():
    p = held(at(9, 5), minute_rows(15, [100, 101]))
    for price, minute in ((10200, 16), (10300, 29), (10400, 31), (10500, 44)):
        p.trade(KEY, price, at(9, minute), grid())
    assert p.closes(KEY, 15, at(9, 15)) == [10000, 10100]
    assert p.closes(KEY, 15, at(9, 30)) == [10000, 10100, 10300]
    assert p.closes(KEY, 15, at(9, 45)) == [10000, 10100, 10300, 10500]
    p.trade(KEY, 9900, at(9, 20), grid())  # late, for a candle already followed by another
    assert p.closes(KEY, 15, at(9, 45)) == [10000, 10100, 10300, 10500]


def test_a_read_inside_a_candle_lends_its_price_until_a_trade_is_seen():
    rows = minute_rows(15, [100, 101]) + [row(at(9, 15), 102), row(at(9, 30), 103)]
    p = held(at(9, 41), rows)
    assert p.closes(KEY, 15, at(9, 45)) == [10000, 10100, 10200, 10300]
    p.trade(KEY, 10350, at(9, 42), grid())
    assert p.closes(KEY, 15, at(9, 45)) == [10000, 10100, 10200, 10350]


def test_a_trade_seen_before_the_answer_came_is_not_lost():
    p = past.Past()
    p.follow(KEY, frozenset({15}))
    p.trade(KEY, 10390, at(9, 40, 59), grid())  # the alert's first trade, the read under way
    rows = minute_rows(15, [100]) + [row(at(9, 15), 102), row(at(9, 30), 103)]
    p.give(KEY, 15, read(rows, minutes=15, now=at(9, 41)))
    assert p.closes(KEY, 15, at(9, 45)) == [10000, 10200, 10390]


def test_a_pause_makes_the_read_not_count_until_the_next_one():
    p = held(at(9, 5), minute_rows(15, [100, 101]))
    p.trade(KEY, 10200, at(9, 16), grid())
    blink = clock.Pause(at(9, 20), at(9, 20, 8))
    assert p.stamp(KEY, 15, "NSE_EQ", market(at(9, 21), [blink])) == at(9, 5)
    gap = clock.Pause(at(9, 20), at(9, 24))
    assert p.stamp(KEY, 15, "NSE_EQ", market(at(9, 25), [gap])) is None
    assert p.stamp(KEY, 15, "NSE_EQ", market(at(9, 25), [clock.Pause(at(9, 20))])) is None
    rows = minute_rows(15, [100, 101]) + [row(at(9, 15), 104)]
    p.give(KEY, 15, read(rows, minutes=15, now=at(9, 25)), since=gap.end)
    assert p.stamp(KEY, 15, "NSE_EQ", market(at(9, 26), [gap])) == at(9, 25)
    # the price the ticks gave before the pause is older than the read's
    assert p.closes(KEY, 15, at(9, 30)) == [10000, 10100, 10400]


def test_a_pause_before_the_open_and_a_day_candle_need_no_second_read():
    p = held(at(9, 5), minute_rows(15, [100, 101]))
    early = clock.Pause(at(9, 6), at(9, 12))
    assert p.stamp(KEY, 15, "NSE_EQ", market(at(9, 16), [early])) == at(9, 5)
    p.give(KEY, 0, read([day_row(BEFORE, 100)], minutes=0))
    assert p.stamp(KEY, 0, "NSE_EQ", market(at(11, 0), [clock.Pause(at(10, 0), at(10, 30))]))


def test_yesterdays_read_is_not_todays_and_is_forgotten_with_the_next():
    p = held(at(9, 5), minute_rows(15, [100, 101]))
    tomorrow = market(at(9, 20))._replace(today=20261209)
    assert p.stamp(KEY, 15, "NSE_EQ", tomorrow) is None
    p.give("NSE_EQ|OTHER", 15, read(minute_rows(15, [1, 1]), minutes=15)._replace(session=20261209))
    assert p.read(KEY, 15) is None


def test_an_edit_keeps_what_is_held_and_a_prune_lets_it_go():
    p = held(at(9, 5), minute_rows(15, [100, 101]))
    p.follow(KEY, frozenset())  # an edit takes the alert out of the Book and puts it back
    p.follow(KEY, frozenset({15}))
    assert p.read(KEY, 15) is not None
    p.prune(set())
    assert p.read(KEY, 15) is None and p._made == {}
