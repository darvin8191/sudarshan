"""Lines on candles of 15 minutes and more, as a run judges them with the 15-minute candles of earlier
days in front of today's: the two presets that waited for them from the first candle of the day, an
average of 200 hourly candles held to a sum worked out here, what is said when they are not there,
and what 250 shares with 90 sessions each cost the loop."""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from datetime import date

import past_fakes as pf
import pytest
from past_fakes import ms
from test_screener_past_figures import weekdays

from sudarshan.alerts.market.clock import Pause
from sudarshan.alerts.market.sessions import epoch_ms
from sudarshan.screener import candles, config, presets, runs, runtime, spec, words
from sudarshan.screener.bars import UNFOLLOWED
from sudarshan.screener.catalog import KEPT
from sudarshan.screener.history import live as past_live
from sudarshan.screener.history import m15
from sudarshan.screener.history.book import Book
from sudarshan.screener.history.days import KEEP_SESSIONS, Day
from sudarshan.screener.history.m15 import Quarter
from sudarshan.screener.history.rows import OK, Read
from sudarshan.screener.runs import Member
from sudarshan.screener.types import DAY, HIT, MISS, NOT_CHECKED, Candle, Series

SHARE = Member("NSE_EQ|INE000A01010", "SHARE000", "NSE", "NSE_EQ", False)
NIFTY = Member("NSE_INDEX|Nifty 50", "NIFTY", "NSE_INDEX", "NSE_INDEX", False)
FUTURE = Member("NSE_FO|1", "SHARE00029DEC26FUT", "NFO", "NSE_FO", False)
TODAY = 20261222
OPEN = epoch_ms(date(2026, 12, 22), 555)
#: The checks at the close of the day's first candle, and of its third.
FIRST, THIRD = OPEN + 15 * 60_000, OPEN + 45 * 60_000
EARLIER = weekdays(20261221, 90)


def made_today(rows: list[Quarter], tf, boundary: int) -> Series:
    """Today's candles of a size from its quarter hours that ended by the boundary, VWAP a rupee
    under each close."""
    size = 375 if tf == DAY else tf
    groups: dict[int, list[Quarter]] = {}
    for q in rows:
        if OPEN + (q.k + 1) * 900_000 <= boundary:
            groups.setdefault(q.k * 15 // size, []).append(q)
    out = []
    for k, group in sorted(groups.items()):
        start = OPEN + k * size * 60_000
        end = min(start + size * 60_000, OPEN + 375 * 60_000)
        out.append(Candle(start, end, TODAY, group[0].o, max(q.h for q in group),
                          min(q.low for q in group), group[-1].c, sum(q.v for q in group), -1,
                          group[-1].c - 100, 0))  # fmt: skip
    return Series.of(tf, out, bool(out) and out[-1].end > boundary)


@pytest.fixture
def source(tmp_path, monkeypatch):
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    made = runtime.LiveSource(None, None, None, settings, lambda: FIRST, pf.calendar_at(tmp_path))
    monkeypatch.setattr(made, "_restore", lambda now: None)
    monkeypatch.setattr(made, "_restore_pauses", lambda now: None)
    made.new_day(FIRST)
    made.today_is, made.book = {}, Book()
    made.book.on = True
    made.past = lambda: made.book if made.book.on else None

    def read(bars, key, tf, market, boundary):
        return made_today(made.today_is.get(key, []), tf, boundary)

    monkeypatch.setattr(candles, "read", read)
    return made


def flat(price: int, k: int, volume: int = 100) -> Quarter:
    return Quarter(k, price, price, price, price, volume)


def hold(
    source, member: Member, earlier: dict[int, list[Quarter]], *, with_15: bool = True
) -> None:
    """The member's earlier days and their 15-minute candles, the sessions before them flat."""
    before = [Day(s, 10_000, 10_000, 10_000, 10_000, 2_500) for s in weekdays(20261221, 200)
              if s < min(earlier)]  # fmt: skip
    days = [*before, *(m15.as_day(s, rows) for s, rows in earlier.items())]
    source.book.put(Read(member.key, member.symbol, OK, complete_to=20261221), days)
    if with_15:
        packed = {s: m15.unpack(m15.pack(rows)) for s, rows in earlier.items()}
        source.book.put_m15(member.key, packed, 0)


def falling(short: int | None = None) -> tuple[dict[int, list[Quarter]], int]:
    """90 sessions of a slow fall, one of them (its place) a Muhurat session of five candles, and
    the last price."""
    out, price = {}, 14_000
    for n, session in enumerate(EARLIER):
        rows = []
        for k in range(5 if n == short else 25):
            price -= 2
            rows.append(Quarter(k, price + 2, price + 4, price - 2, price, 100))
        out[session] = rows
    return out, price


def follow(source, *members: Member, cp: int = 9_990) -> None:
    source._universes = {"fno_stocks": [m for m in members if m is not NIFTY],
                         "bench:NIFTY": [m for m in members if m is NIFTY]}  # fmt: skip
    for member in members:
        source._last[member.key] = {"ltp": 102.0, "cp": cp / 100}


def judged(source, stored: dict, boundary: int = FIRST, member: Member = SHARE):
    plan = spec.compile_plan(spec.check(stored))
    found = asyncio.run(runs.evaluate(plan, [member], source, source.context(boundary, TODAY)))
    return found[0].outcome


def said(outcome) -> str:
    assert outcome.kind == NOT_CHECKED, outcome
    return words.not_checked_words(outcome.why)


def one_line(left: dict, op: str = "gt", right: dict | None = None, tf: int = 15) -> dict:
    line = {"id": "c1", "on": True, "left": left, "op": op, "right": right or {"num": "0"}}
    return {"schema": 1, "name": "A line", "universe": {"kind": "fno_stocks"},
            "run": {"on": "close", "tf": tf}, "where": {"all": [line]}}  # fmt: skip


def quiet_but_sagging() -> dict[int, list[Quarter]]:
    """100.00 for months, 99.90 in the last hour of yesterday: EMA 20 is just under EMA 50."""
    out = {s: [flat(10_000, k) for k in range(25)] for s in EARLIER}
    out[20261221] = [flat(10_000 if k < 21 else 9_990, k) for k in range(25)]
    return out


# ---- the presets --------------------------------------------------------------------------------
CROSS = presets.preset("ema_cross_15").spec


def test_the_15_minute_cross_is_judged_at_the_close_of_the_days_first_candle(source):
    follow(source, SHARE)
    hold(source, SHARE, quiet_but_sagging())
    source.today_is[SHARE.key] = [Quarter(0, 10_000, 10_200, 10_000, 10_200, 900)]
    found = judged(source, CROSS)
    assert found.kind == HIT, found
    source.today_is[SHARE.key] = [Quarter(0, 9_990, 9_990, 9_900, 9_900, 900)]
    assert judged(source, CROSS).kind == MISS


@pytest.mark.parametrize("short", [None, 12])
def test_the_supertrend_turn_is_judged_at_the_close_of_the_days_first_candle(source, short):
    """Falling for three weeks, then a wide day up on three times the volume: the day turns above its
    Supertrend at once, and so does the hour that is still forming. A Muhurat session among the 90
    changes nothing of it (review of v0.29.0, 1)."""
    stored = presets.preset("supertrend_turn").spec
    earlier, price = falling(short)
    follow(source, SHARE, cp=price)
    hold(source, SHARE, earlier)
    source.today_is[SHARE.key] = [Quarter(0, price, price + 900, price, price + 900, 7_500)]
    assert judged(source, stored).kind == HIT
    source.today_is[SHARE.key] = [Quarter(0, price, price + 5, price, price + 5, 7_500)]
    assert judged(source, stored).kind == MISS


# ---- a day not watched from its open (review of v0.29.0, 2) ----------------------------------------
AT_11 = OPEN + 105 * 60_000
LATE = Pause(OPEN, AT_11, UNFOLLOWED)


def up_from_the_open(source) -> list[Quarter]:
    """Three weeks of a slow fall, then a day 1.2% up from its open: EMA 20 crosses EMA 50 on the
    15-minute candle that closes at 10:45. The whole day's quarter hours."""
    earlier, price = {}, 11_000
    for session in EARLIER:
        rows = []
        for k in range(25):
            price -= 2 if session >= 20261201 else 0
            rows.append(Quarter(k, price, price + 2, price - 2, price, 100))
        earlier[session] = rows
    follow(source, SHARE, cp=price)
    hold(source, SHARE, earlier)
    top = round(price * 1.012)
    return [Quarter(k, top + k, top + k + 5, top + k - 3, top + k + 2, 1_500) for k in range(25)]


def checks(source, stored: dict) -> dict[str, object]:
    """The outcome at each close of a 15-minute candle today, by its time."""
    out = {}
    for k in range(1, 26):
        minute = 555 + 15 * k
        out[f"{minute // 60:02d}:{minute % 60:02d}"] = judged(source, stored, OPEN + k * 900_000)
    return out


def test_a_share_first_followed_at_eleven_tells_no_cross_of_the_morning(source):
    whole = up_from_the_open(source)
    source.today_is[SHARE.key] = whole
    assert [at for at, found in checks(source, CROSS).items() if found.kind == HIT] == ["10:45"]
    source.today_is[SHARE.key] = whole[7:]
    source.bars.restore_gaps([(SHARE.key, LATE)])
    after = {at: found for at, found in checks(source, CROSS).items() if at > "11:00"}
    assert {found.kind for found in after.values()} == {NOT_CHECKED}, "it was told at 12:30 as new"
    assert said(after["12:30"]) == (
        "Not checked: the screener has no prices of it from 09:15 to 11:00 today, so this line cannot "
        "go on from the candles of earlier days; it does again from tomorrow's first candle"
    )


def test_a_line_today_can_carry_warms_up_from_the_first_candle_seen(source):
    whole = up_from_the_open(source)
    line = one_line({"ind": "sma", "p": {"length": 10}, "tf": 15})
    source.today_is[SHARE.key] = whole
    assert judged(source, line).kind == HIT, "from yesterday's candles, at 09:30"
    source.today_is[SHARE.key] = whole[7:]
    source.bars.restore_gaps([(SHARE.key, LATE)])
    found = checks(source, line)
    assert said(found["11:15"]) == "Not checked: warming up (1 of 10 candles so far)"
    assert said(found["13:15"]) == "Not checked: warming up (9 of 10 candles so far)"
    assert found["13:30"].kind == HIT
    own = sum(q.c for q in whole[7:17]) / 1000
    assert float(found["13:30"].values["c1"]["l"]) == pytest.approx(own, abs=0.01)


def test_the_night_is_joined_for_a_size_whose_every_candle_was_seen_in_part(source):
    """Followed from 09:40: the first quarter hour is missing, the first hour only marked."""
    whole = up_from_the_open(source)
    source.today_is[SHARE.key] = whole[1:]
    source.bars.restore_gaps([(SHARE.key, Pause(OPEN, OPEN + 25 * 60_000, UNFOLLOWED))])
    hourly = one_line({"ind": "sma", "p": {"length": 20}, "tf": 60}, tf=60)
    assert judged(source, hourly, OPEN + 60 * 60_000).kind == HIT
    quarter = one_line({"ind": "sma", "p": {"length": 30}, "tf": 15})
    assert "from 09:15 to 09:40 today" in said(judged(source, quarter, OPEN + 60 * 60_000))


@pytest.mark.parametrize(
    ("pauses", "whole"),
    [
        ([(45, 105)], True),  # the prices paused 10:00 to 11:00
        ([(45, 60)], True),  # exactly one candle
        ([(46, 74)], False),  # inside two candles, both there and marked
        ([(46, 60), (60, 75)], True),  # two that meet hold the 10:15 candle
        ([(50, 58), (45, 52), (57, 60)], True),  # three that overlap hold the 10:00 one
        ([(-30, 0)], False),  # over before the open
        ([(0, 5)], False),  # a slow start
        ([(400, 460)], False),  # after the close
    ],
)
def test_a_pause_of_the_prices_counts_when_it_holds_a_whole_candle(source, pauses, whole):
    rows = up_from_the_open(source)
    source.today_is[SHARE.key] = rows
    made = tuple(Pause(OPEN + a * 60_000, OPEN + b * 60_000) for a, b in pauses)
    source.market = source.market._replace(pauses=made)
    found = judged(
        source, one_line({"ind": "sma", "p": {"length": 30}, "tf": 15}), OPEN + 14 * 900_000
    )
    assert (found.kind == NOT_CHECKED) is whole


def test_a_pause_that_lasts_counts_up_to_the_check_and_the_next_day_starts_clean(source):
    grid = source.market.sessions["NSE_EQ"]
    lasting = [Pause(OPEN + 45 * 60_000, None)]
    unseen = past_live.unseen_candle
    assert unseen(lasting, 15, grid, OPEN + 59 * 60_000) is None
    assert unseen(lasting, 15, grid, OPEN + 60 * 60_000) == (OPEN + 45 * 60_000, OPEN + 60 * 60_000)
    # the short last candle of 60 minutes, 15:15 to 15:30
    last = [Pause(OPEN + 360 * 60_000, OPEN + 375 * 60_000)]
    assert (
        unseen(last, 60, grid, grid.end) is not None and unseen(last, 240, grid, grid.end) is None
    )
    tomorrow = replace(grid, start=grid.start + 86_400_000, end=grid.end + 86_400_000)
    assert unseen([LATE], 15, tomorrow, tomorrow.end) is None


def test_an_index_line_is_not_joined_across_a_pause_either(source):
    """What a relative strength line reads of NIFTY 50: today's own candles alone."""
    follow(source, SHARE, NIFTY)
    hold(source, NIFTY, {s: [flat(2_600_000, k, 0) for k in range(25)] for s in EARLIER})
    source.today_is[NIFTY.key] = [flat(2_610_000, k, 0) for k in range(8)]
    assert len(source._candles(NIFTY.key, 15, OPEN + 8 * 900_000)) > 1_000
    source.market = source.market._replace(pauses=(Pause(OPEN + 30 * 60_000, OPEN + 60 * 60_000),))
    assert len(source._candles(NIFTY.key, 15, OPEN + 8 * 900_000)) == 8


# ---- the figures --------------------------------------------------------------------------------
def test_an_average_of_200_hourly_candles_is_settled_at_the_first_check(source):
    """The EMA of 200 candles of 60 minutes against the same recursion over candles put together by
    hand: seven an ordinary day, the last of them of a quarter of an hour."""
    price, earlier, closes = 10_000, {}, []
    for n, session in enumerate(EARLIER):
        rows = []
        for k in range(25):
            price += 7 if (n + k) % 3 else -11
            rows.append(Quarter(k, price, price + 5, price - 5, price, 100 + k))
        earlier[session] = rows
        closes += [rows[k].c for k in (3, 7, 11, 15, 19, 23, 24)]
    follow(source, SHARE, cp=price)
    hold(source, SHARE, earlier)
    source.today_is[SHARE.key] = [Quarter(0, price, price + 90, price, price + 70, 900)]
    assert len(closes) == KEPT[60] == 630, "with today's forming hour, one more than is kept"
    ema = closes[1]
    for close in [*closes[2:], price + 70]:
        ema += (close - ema) * 2 / 201
    stored = one_line({"ind": "ema", "p": {"length": 200}, "tf": 60})
    found = judged(source, stored)
    assert found.kind == HIT
    assert float(found.values["c1"]["l"]) == pytest.approx(ema / 100, abs=0.02)


@pytest.mark.parametrize(
    ("left", "boundary", "want"),
    [
        # the last four candles at the first check: three of yesterday's and today's
        ({"ind": "highest", "p": {"length": 4, "source": "high"}, "tf": 15}, FIRST, "101.90"),
        ({"field": "close", "tf": 15, "at": {"ago": 1}}, FIRST, "99.90"),
        ({"field": "close", "tf": 15, "at": "last_prev_day"}, THIRD, "99.90"),
        ({"field": "volume", "tf": 15, "at": {"ago": 3}}, THIRD, "250"),
        # yesterday's last hour ended at 15:30 after a quarter of an hour
        ({"field": "close", "tf": 60, "at": {"ago": 2}}, THIRD, "100.10"),
        ({"field": "volume", "tf": 60, "at": {"ago": 1}}, THIRD, "250"),
        ({"field": "volume", "tf": 60, "at": {"ago": 2}}, THIRD, "400"),
    ],
)
def test_what_a_line_reads_across_the_night(source, left, boundary, want):
    earlier = quiet_but_sagging()
    earlier[20261221] = [flat(10_000, k) for k in range(22)] + [
        Quarter(22, 10_000, 10_190, 10_000, 10_010, 100), flat(10_010, 23), flat(9_990, 24, 250)
    ]  # fmt: skip
    follow(source, SHARE)
    hold(source, SHARE, earlier)
    source.today_is[SHARE.key] = [flat(10_020, k, 50) for k in range(3)]
    found = judged(source, one_line(left), boundary)
    assert found.kind == HIT and found.values["c1"]["l"] == want


def test_relative_strength_measures_the_index_over_the_same_candles(source):
    """Up 2% against a level index over the last 10 candles, at the day's first check."""
    follow(source, SHARE, NIFTY)
    hold(source, SHARE, {s: [flat(10_000, k) for k in range(25)] for s in EARLIER})
    hold(source, NIFTY, {s: [flat(2_600_000, k, 0) for k in range(25)] for s in EARLIER})
    source.today_is = {SHARE.key: [flat(10_200, 0)], NIFTY.key: [flat(2_600_000, 0)]}
    found = judged(source, one_line({"ind": "rs", "p": {"n": 10, "index": "NIFTY50"}, "tf": 15}))
    assert found.kind == HIT and found.values["c1"]["l"] == "2"


# ---- when they are not there ----------------------------------------------------------------------
NO = "Not checked: "


def test_what_is_said_when_the_earlier_candles_are_not_there(source):
    follow(source, SHARE)
    source.today_is[SHARE.key] = [flat(10_000, 0)]
    source.book.on = False
    assert said(judged(source, CROSS)) == (
        NO
        + "needs past days, which are switched off: 151 candles of 15 minutes, and a day gives 25"
    )
    long_5 = one_line({"ind": "ema", "p": {"length": 50}, "tf": 5}, tf=5)
    only_15 = (
        NO + "needs 150 candles of 5 minutes; a day gives 75, and of earlier days only candles of "
        "15 minutes are kept: use 15, 30 or 60 minutes, or a shorter length"
    )
    assert said(judged(source, long_5, OPEN + 300_000)) == only_15
    source.book.on = True
    assert said(judged(source, long_5, OPEN + 300_000)) == only_15
    assert said(judged(source, CROSS)) == (
        NO + "its past days are not read yet; they are read after the close and before 08:30"
    )
    hold(source, SHARE, quiet_but_sagging(), with_15=False)
    assert said(judged(source, CROSS)) == (
        NO + "its 15-minute candles of earlier days are not read yet; they are read after the "
        "close and before 08:30"
    )
    # yesterday's did not come: nothing is judged across the hole
    earlier = quiet_but_sagging()
    hold(source, SHARE, earlier)
    source.book.put_m15(SHARE.key, {}, 0)
    parts = source.book._m15[SHARE.key].parts()
    parts.pop(20261221)
    source.book._m15[SHARE.key] = m15.Sessions(parts.items(), source.book._clock.span)
    assert said(judged(source, CROSS)) == (
        NO + "its 15-minute candles end on 18 Dec 2026; they are read after the close and before "
        "08:30"
    )


def test_on_the_day_of_a_split_earlier_candles_are_not_compared_with(source):
    follow(source, SHARE, cp=2_000)  # the exchange's previous close: five for one overnight
    hold(source, SHARE, quiet_but_sagging())
    source.today_is[SHARE.key] = [flat(2_000, 0)]
    assert "today's previous close and the stored close do not match" in said(judged(source, CROSS))
    # a line today's own candles can carry is judged on those, once there are enough
    short = one_line({"ind": "sma", "p": {"length": 3, "source": "close"}, "tf": 15})
    assert said(judged(source, short)) == NO + "warming up (1 of 3 candles so far)"
    source.today_is[SHARE.key] = [flat(2_000, k) for k in range(3)]
    found = judged(source, short, THIRD)
    assert found.kind == HIT and found.values["c1"]["l"] == "20.00"


def test_volumes_of_before_a_split_are_not_added_up_with_todays(source):
    follow(source, SHARE)
    hold(source, SHARE, quiet_but_sagging())
    source.today_is[SHARE.key] = [flat(10_000, 0)]
    line = one_line({"ind": "sma", "p": {"length": 5, "source": "volume"}, "tf": 15})
    assert judged(source, line).kind == HIT
    source.book.old_shares_m15(SHARE.key, 20261221)
    assert judged(source, line).kind == NOT_CHECKED
    price = one_line({"ind": "sma", "p": {"length": 5, "source": "close"}, "tf": 15})
    assert judged(source, price).kind == HIT, "its prices are on today's footing"


def test_a_future_is_judged_on_today_alone_or_says_that_no_past_is_kept(source):
    source._universes = {"fno_futures": [FUTURE]}
    source._last[FUTURE.key] = {"ltp": 100.0, "cp": 99.0}
    source.today_is[FUTURE.key] = [flat(10_000, k) for k in range(3)]
    short = one_line({"ind": "sma", "p": {"length": 3, "source": "close"}, "tf": 15})
    assert judged(source, short, THIRD, FUTURE).kind == HIT
    assert said(judged(source, CROSS, THIRD, FUTURE)) == (
        NO + "past days are kept for shares and indices, not for futures and options"
    )


# ---- what it costs ----------------------------------------------------------------------------------
def test_a_slice_of_shares_on_90_sessions_of_candles_leaves_the_loop_its_turns(source):
    members = [Member(f"NSE_EQ|INE{n:03d}A01010", f"S{n}", "NSE", "NSE_EQ", False)
               for n in range(250)]  # fmt: skip
    earlier = {s: [Quarter(k, 10_000 + k, 10_050, 9_950, 10_000 + (n * k) % 40, 1_000 + k)
                   for k in range(25)] for n, s in enumerate(EARLIER)}  # fmt: skip
    long_ago = [Day(s, 10_000, 10_050, 9_950, 10_000, 9) for s in weekdays(20261221, KEEP_SESSIONS)
                if s < EARLIER[0]]  # fmt: skip
    days = (*long_ago, *(m15.as_day(s, rows) for s, rows in earlier.items()))
    packed = {s: m15.unpack(m15.pack(rows)) for s, rows in earlier.items()}
    follow(source, *members)
    for member in members:
        source.book.put(Read(member.key, member.symbol, OK, complete_to=20261221), days)
        source.book.put_m15(member.key, packed, 0)
        source.today_is[member.key] = [flat(10_100, 0)]
    lines = [
        {"ind": "ema", "p": {"length": 200}, "tf": 15}, {"ind": "ema", "p": {"length": 200}, "tf": 60},
        {"ind": "rsi", "p": {"length": 14}, "tf": 30}, {"ind": "sma", "p": {"length": 50}, "tf": 60},
        {"ind": "supertrend", "p": {"atr_length": 7, "factor": "3"}, "tf": 60},
        {"ind": "ema", "p": {"length": 50}, "tf": "D"},
    ]  # fmt: skip
    where = [{"id": f"c{n}", "on": True, "left": op, "op": "gte", "right": {"num": "0"}}
             for n, op in enumerate(lines)]  # fmt: skip
    plan = spec.compile_plan(spec.check({**one_line(lines[0]), "where": {"all": where}}))

    async def longest() -> float:
        gaps, last = [], time.thread_time()

        def mark():
            nonlocal last
            now = time.thread_time()
            gaps.append(now - last)
            last = now

        found = await runs.evaluate(
            plan, members, source, source.context(FIRST, TODAY), yielder=mark
        )
        mark()
        assert all(item.outcome.kind == HIT for item in found), found[0].outcome
        return max(gaps)

    asyncio.run(longest())  # the library's first call imports
    took = min(asyncio.run(longest()) for _ in range(3))
    assert took < 0.05, f"a slice of shares held the loop for {took * 1000:.0f} ms"


def test_the_first_check_of_the_day_is_at_half_past_nine():
    assert ms(2026, 12, 22, 9, 30) == FIRST and ms(2026, 12, 22, 10, 0) == THIRD
