"""The 15-minute candles of earlier days, the pure part (history/m15.py): Upstox's answer as sessions,
the check against the day candle, the packed form, and the candles of every size made of them, each
held to a plain reference written here from the rule alone."""

from __future__ import annotations

import random
from datetime import date

import numpy as np
import pytest
from test_screener_past_figures import weekdays

from sudarshan.alerts.market.sessions import epoch_ms, key_day
from sudarshan.screener.catalog import KEPT
from sudarshan.screener.history import m15
from sudarshan.screener.history.days import Day, Unusable
from sudarshan.screener.history.m15 import Hours, Quarter
from sudarshan.screener.types import OLD_SHARES, Candle, Series

USUAL = Hours(9 * 60 + 15, 15 * 60 + 30)
#: Muhurat trading on Sunday 8 November 2026, cash 14:20 to 15:30.
MUHURAT = Hours(14 * 60 + 20, 15 * 60 + 30)


def row(stamp: str, o=100.0, h=101.0, low=99.0, c=100.5, v=10, oi=0) -> list:
    return [f"{stamp}:00+05:30", o, h, low, c, v, oi]


def answer(*rows) -> dict:
    return {"status": "success", "data": {"candles": list(rows)}}


def read(*rows, index=False, last=20261222, hours=USUAL):
    return m15.read(answer(*rows), index=index, last=last, hours_of=lambda session: hours)


# ---- the answer ---------------------------------------------------------------------------------
def test_an_answer_becomes_sessions_of_candles_oldest_first():
    got = read(
        row("2026-12-22T09:30", 101, 103, 100, 102, 7),
        row("2026-12-22T09:15", 100, 101, 99, 100.5, 5),
        row("2026-12-21T15:15", 90, 92, 89, 91.05, 3),
    )
    assert got == {
        20261221: (Quarter(24, 9000, 9200, 8900, 9105, 3),),
        20261222: (
            Quarter(0, 10000, 10100, 9900, 10050, 5),
            Quarter(1, 10100, 10300, 10000, 10200, 7),
        ),
    }


def test_what_is_outside_the_session_goes_where_todays_own_bars_put_it():
    """The closing auction's price belongs to the last candle; the pre-open and the post-close
    session belong to none."""
    got = read(
        row("2026-12-22T15:45", 200, 200, 200, 200, 9),
        row("2026-12-22T15:30", 104, 106, 104, 106, 50),
        row("2026-12-22T15:15", 100, 101, 99, 100, 5),
        row("2026-12-22T09:00", 300, 300, 300, 300, 9),
    )
    assert got == {20261222: (Quarter(24, 10000, 10600, 9900, 10600, 55),)}


def test_a_special_sessions_candles_count_from_its_own_open():
    got = read(
        row("2026-11-08T15:15", c=100), row("2026-11-08T14:30", 102, 104, 102, 103, 4),
        row("2026-11-08T14:15", 100, 101, 99, 101, 2), row("2026-11-08T14:00", 1, 1, 1, 1, 1),
        hours=MUHURAT,
    )  # fmt: skip
    # Upstox's 14:15 candle holds the trades from 14:20 on: it and the 14:30 one are the first
    assert [q.k for q in got[20261108]] == [0, 3]
    assert got[20261108][0] == Quarter(0, 10000, 10400, 9900, 10300, 6)
    assert m15.read(answer(row("2026-11-08T14:30")), index=False, last=20261222,
                    hours_of=lambda s: None) == {}  # fmt: skip


def test_a_candle_without_a_trade_is_none_of_a_shares_and_one_of_an_indexs():
    flat = row("2026-12-22T09:15", v=0)
    assert read(flat) == {}
    assert read(flat, index=True) == {20261222: (Quarter(0, 10000, 10100, 9900, 10050, 0),)}


def test_a_later_session_than_asked_for_is_left_out():
    assert read(row("2026-12-23T09:15"), last=20261222) == {}


@pytest.mark.parametrize(
    "payload",
    [
        None, [], {"status": "error"}, {"status": "success", "data": {"candles": None}},
        {"status": "error", "data": {"candles": []}},
        answer(["2026-12-22T09:15:00+05:30", 1, 1, 1]), answer("text"),
        answer(row("2026-12-22T09:15", o=None)), answer(row("2026-12-22T09:15", c=0)),
        answer(row("2026-12-22T09:15", h=float("nan"))), answer(row("2026-12-22T09:15", low=-3)),
        answer(row("2026-12-22T09:15", h=30_000_000.0)),  # more than any share's price
        answer(row("2026-12-22T09:15", v=None)), answer(row("2026-12-22T09:15", v=-1)),
        answer(row("2026-12-22T09:15", v=True)), answer(row("22 December")),
        answer([20261222, 1, 1, 1, 1, 1, 0]),
        answer(row("2026-12-22T09:15"), row("2026-12-22T09:15", c=99)),
        answer(*[row("2026-12-22T09:15")] * (m15.ROWS_MAX + 1)),
    ],
)  # fmt: skip
def test_an_answer_that_cannot_be_read_whole_is_not_used(payload):
    with pytest.raises(Unusable):
        m15.read(payload, index=False, last=20261222, hours_of=lambda session: USUAL)


# ---- against the day candle ---------------------------------------------------------------------
@pytest.mark.parametrize(
    ("own", "same"),
    [
        ((10_000, 10_500, 9_800, 10_200), True),
        ((10_000, 10_500, 9_800, 10_450), True),  # the official close, 2.4% from the last trade
        ((10_000, 10_100, 9_800, 10_200), True),  # the day's high was the opening auction's
        ((10_000, 10_100, 9_800, 10_450), False),  # two of the three differ
        ((5_000, 5_250, 4_900, 5_100), False),  # a one for one bonus since
        ((9_524, 10_000, 9_333, 9_714), False),  # one for twenty, the smallest
    ],
)
def test_two_of_high_low_and_close_must_be_the_days(own, same):
    day = Day(20261221, 10_000, 10_500, 9_800, 10_200, 1_000)
    assert m15.agrees(Day(20261221, *own, 900), day) is same


def test_all_sessions_at_once_are_held_to_the_same_rule():
    """``Sessions.missing`` over many sessions against ``agrees`` one by one."""
    rng, near = random.Random(11), 0
    sessions = [20260101 + n for n in range(300)]
    held = {s: [Quarter(0, 10_000, 10_000 + rng.randint(0, 600), 10_000 - rng.randint(0, 600),
                        10_000 + rng.randint(-300, 300), 5)] for s in sessions[::2]}  # fmt: skip
    held[sessions[4]] = []
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], lambda s: (0, 1))
    days = [Day(s, 1, 10_000 + rng.randint(0, 600), 10_000 - rng.randint(0, 600),
                10_000 + rng.randint(-300, 300), 1) for s in sessions]  # fmt: skip
    found = own.missing(np.array(sessions), np.array([(d.h, d.low, d.c) for d in days]))
    for session, day, missing in zip(sessions, days, found.tolist(), strict=True):
        rows = held.get(session)
        want = rows is None or (bool(rows) and not m15.agrees(m15.as_day(session, rows), day))
        assert missing is want, session
        near += rows is not None and not want
    assert 20 < near < 140, "both kinds are among them"
    assert m15.Sessions([], span).missing(np.array([1, 2]), np.zeros((2, 3))).tolist() == [True] * 2


def test_a_whole_session_has_every_quarter_hour_but_the_last():
    """An index's, or an F&O share's: one with a hole in the middle was kept as whole (review of
    v0.29.0, 4)."""
    full = [Quarter(k, 1, 1, 1, 1, 1) for k in range(25)]
    assert m15.whole(full, USUAL) and m15.whole(full[:24], USUAL), "until Dec 2026 none at 15:15"
    for k in range(24):
        assert not m15.whole(full[:k] + full[k + 1 :], USUAL), k
    assert not m15.whole(full[:23], USUAL) and not m15.whole([], USUAL)
    # the exchange stood still when the leading index has no candle either
    halted, index = full[:5] + full[9:], frozenset(range(25)) - {5, 6, 7, 8}
    assert m15.whole(halted, USUAL, index) and not m15.whole(halted[:-2], USUAL, index)
    assert not m15.whole([], USUAL, index)
    assert (
        m15.ends(halted, USUAL) and not m15.ends(full[1:], USUAL) and not m15.ends(full[:23], USUAL)
    )


def test_another_share_may_rest_for_an_hour_but_not_lose_a_fifth_of_the_day():
    full = [Quarter(k, 1, 1, 1, 1, 40) for k in range(25)]
    day = Day(20261221, 1, 1, 1, 1, 1_000)
    assert not m15.short(full, day, USUAL) and not m15.short(full[:4], day._replace(v=160), USUAL)
    assert not m15.short(full[:20], day, USUAL), "800 of 1,000: a quiet end of the day"
    assert m15.short(full[:19], day, USUAL) and m15.short(full[:15], day, USUAL)
    # every quarter hour is there: a block of shares counted in the day alone is no hole
    assert not m15.short(full, day._replace(v=5_000), USUAL)
    assert not m15.short(full[:24], day._replace(v=5_000), USUAL)


def test_the_quarter_hours_of_a_session_held():
    held = made_up(6, SESSIONS)
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], span)
    assert {s: own.quarters(s) for s in SESSIONS} == {s: {q.k for q in r} for s, r in held.items()}
    assert (
        own.quarters(20261220)
        == own.quarters(20270101)
        == m15.Sessions([], span).quarters(1)
        == set()
    )


def test_a_session_comes_back_as_it_was_packed():
    rows = [Quarter(0, 1, 2_147_483_647, 1, 5, 3), Quarter(24, 7, 8, 6, 7, 5_000_000_000)]
    packed = m15.pack(rows)
    assert m15.unpack(packed).T.tolist() == [list(r) for r in rows]
    assert m15.unpack(m15.pack([])).shape == (6, 0)
    with pytest.raises(ValueError, match="not whole"):
        import zlib

        m15.unpack(zlib.compress(b"\0" * 26))


# ---- the candles of every size ------------------------------------------------------------------
def span(session: int) -> tuple[int, int]:
    return epoch_ms(key_day(session), 555), epoch_ms(key_day(session), 930)


def made_up(seed: int, sessions: list[int]) -> dict[int, list[Quarter]]:
    """Quarter hours with holes, and one session without any."""
    rng = random.Random(seed)
    out = {}
    for n, session in enumerate(sessions):
        slots = [] if n == 2 else sorted(rng.sample(range(25), rng.randint(1, 25)))
        rows = []
        for k in slots:
            o, c = rng.randint(9_000, 11_000), rng.randint(9_000, 11_000)
            rows.append(Quarter(k, o, max(o, c) + rng.randint(0, 90), min(o, c) - rng.randint(0, 90),
                                c, rng.randint(1, 10**9)))  # fmt: skip
        out[session] = rows
    return out


def by_hand(held: dict[int, list[Quarter]], tf: int) -> list[Candle]:
    """The candles of ``tf`` minutes, one by one: every quarter hour goes into the candle its minute
    falls in, counted from 09:15, and the last one ends at 15:30."""
    out = []
    for session, rows in held.items():
        opens, closes = span(session)
        candles: dict[int, list] = {}
        for q in rows:
            minute = q.k * 15
            candles.setdefault(minute // tf, []).append(q)
        for k, group in sorted(candles.items()):
            start = opens + k * tf * 60_000
            out.append(Candle(start, min(start + tf * 60_000, closes), session, group[0].o,
                              max(q.h for q in group), min(q.low for q in group), group[-1].c,
                              sum(q.v for q in group)))  # fmt: skip
    return out


def rows_of(series: Series) -> list[Candle]:
    return [series.candle(n) for n in range(len(series))]


SESSIONS = [20261214, 20261215, 20261216, 20261217, 20261218, 20261221]


@pytest.mark.parametrize("tf", m15.TFS)
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_candles_of_every_size_are_the_quarter_hours_put_together(tf, seed):
    held = made_up(seed, SESSIONS)
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], span)
    opens = epoch_ms(date(2026, 12, 22), 555)
    today = [Candle(opens, opens + tf * 60_000, 20261222, 1, 2, 1, 2, 5, 7, 9, 0)]
    whole = own.in_front(tf, 0, len(own), Series.of(tf, today, True), 10_000, 20261215)
    want = [c._replace(flags=OLD_SHARES if c.session <= 20261215 else 0) for c in by_hand(held, tf)]
    assert rows_of(whole) == want + today and whole.forming and whole.tf == tf
    assert not whole.c.flags.writeable
    # from the second session on, and before the last one
    part = own.in_front(tf, 1, 5, Series.of(tf, today), 10_000, 0)
    middle = {s: r for s, r in held.items() if 20261215 <= s <= 20261218}
    assert rows_of(part) == by_hand(middle, tf) + today
    # at most so many, today's among them
    most = own.in_front(tf, 0, len(own), Series.of(tf, today), 4, 0)
    assert rows_of(most) == by_hand(held, tf)[-3:] + today
    assert rows_of(own.in_front(tf, 0, len(own), Series.of(tf, today), 1, 0)) == today


@pytest.mark.parametrize("tf", m15.TFS)
def test_the_cap_counts_from_the_newest_candle_whatever_is_held(tf):
    """A cap a little above what is held gave a handful of candles instead of all of them (review
    of v0.29.0, 1): every cap from one to well past the count."""
    held = made_up(4, SESSIONS)
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], span)
    opens = epoch_ms(date(2026, 12, 22), 555)
    today = [Candle(opens, opens + tf * 60_000, 20261222, 1, 2, 1, 2, 5, 7, 9, 0)]
    before = by_hand(held, tf)
    for most in range(1, 2 * len(before) + 20):
        got = rows_of(own.in_front(tf, 0, len(own), Series.of(tf, today), most, 0))
        want = before[len(before) - (most - 1) :] if most - 1 < len(before) else before
        assert got == want + today, most


@pytest.mark.parametrize("tf", m15.TFS)
@pytest.mark.parametrize("sessions,short", [(90, 5), (90, 25), (89, 25), (60, 25), (3, 25)])
def test_a_short_session_or_too_few_of_them_leaves_every_candle_there(tf, sessions, short):
    """One Muhurat session of five candles among the 90 left 4 of 625 hourly candles."""
    held = {s: [Quarter(k, 10_000, 10_010, 9_990, 10_000 + k, 5) for k in range(25)]
            for s in weekdays(20261221, sessions)}  # fmt: skip
    muhurat = list(held)[sessions // 2]
    held[muhurat] = held[muhurat][:short]
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], span)
    opens = epoch_ms(date(2026, 12, 22), 555)
    today = [Candle(opens, opens + tf * 60_000, 20261222, 1, 2, 1, 2, 5, 7, 9, 0)]
    got = own.in_front(tf, 0, len(own), Series.of(tf, today), KEPT[tf], 0)
    there = sum(-(-len(rows) * 15 // tf) for rows in held.values())
    assert len(got) == min(there + 1, KEPT[tf]) and rows_of(got)[-1] == today[0]


def test_sessions_are_taken_apart_and_put_together_again():
    held = made_up(5, SESSIONS)
    own = m15.Sessions([(s, m15.unpack(m15.pack(r))) for s, r in held.items()], span)
    parts = own.parts()
    assert {s: c.T.tolist() for s, c in parts.items()} == {
        s: [list(q) for q in r] for s, r in held.items()
    }
    assert own.day(20261216) is None, "a session Upstox has no candle of"
    assert own.day(20261221) == m15.as_day(20261221, held[20261221])
    assert own.day(20261220) is None and own.day(20261230) is None, "not held"
    assert own.bounds(20261215, 20261221) == (2, 5) and own.bounds(20261230, 20261201) == (0, 0)
    assert len(m15.Sessions([], span)) == 0
    columns = (own.k, own.o, own.h, own.low, own.c, own.v)
    assert all(column.base is None for column in columns), "a view would keep its table in memory"
    assert np.array_equal(own.first, np.cumsum([0, *(len(r) for r in held.values())]))
