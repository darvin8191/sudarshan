"""Breaks of the previous day's high and low, and crossings of its close (M10.2 type 2b, kind
prev_day): the golden vectors (vectors/prev_day.json) on the engine and as a recording; which day
"previous" is; the waiting words; a split; a late start; the closing auction; what is saved or
refused; and the lines the owner reads."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from candles_fakes import (
    BEFORE,
    DAY,
    FUTURE,
    INDEX,
    SHARE,
    Day,
    alert,
    at,
    day_row,
    read,
)

from sudarshan.alerts.market import check, clock, sessions, spec, words
from sudarshan.alerts.market.kinds import prev_day

VECTORS = json.loads((Path(__file__).parent / "vectors" / "prev_day.json").read_text("utf-8"))
KEY = SHARE["instrument_key"]
HIGH = {"what": "high"}
MIN = 60_000
WAYS = {1: "up", -1: "down"}


def day_candle(high: float, low: float, close: float, day: date = BEFORE, **more):
    """The read of 09:05: a few day candles, the last one ``day``'s."""
    rows = [day_row(date(2026, 12, n), close) for n in (1, 2, 3, 4)] + [
        day_row(day, close, high, low)]  # fmt: skip
    return read(rows, minutes=0, count=1, **more)


def day_of(one: spec.Alert, previous=(100, 90, 95), **more) -> Day:
    day = Day(one, **more)
    day.give(one.key, 0, day_candle(*previous))
    day.close = previous[2]
    return day


def trade(day: Day, price: float, now: int, key: str = KEY, **more):
    return day.trade(price, now, key, **({"cp": day.close} | more))


def card(day: Day, now: int = 0, id_: int = 1) -> str | None:
    reason = day.book.waiting_reason(id_, now)
    return None if reason is None else words.note_words(reason)


def alert_of(case: dict, **fields) -> spec.Alert:
    params = {name: case[name] for name in ("what", "direction") if name in case}
    during = case.get("set") == "during"
    return alert(params, "prev_day", set_at=at(9, 14, 30) + (MIN if during else 0), **fields)


def told(case: dict, day: Day) -> list:
    return [[(fire.at - at(9, 15)) // MIN, WAYS[fire.direction], fire.value / 100]
            for fire in day.fires]  # fmt: skip


# ---- the vectors -------------------------------------------------------------------------------


@pytest.mark.parametrize("case", VECTORS["break"], ids=[v["id"] for v in VECTORS["break"]])
def test_a_break_vector(case):
    fields = {"frequency": case["frequency"]} if "frequency" in case else {}
    one = alert_of(case, **fields)
    day = day_of(one, case["previous"])
    for n, price in enumerate(case["trades"]):
        trade(day, price, at(9, 15) + n * MIN)
    assert told(case, day) == case["fires"]


@pytest.mark.parametrize("case", VECTORS["close"], ids=[v["id"] for v in VECTORS["close"]])
def test_a_candle_close_vector(case):
    day = day_of(alert_of(case, frequency="at_close", candle=5), case["previous"])
    for n, price in enumerate(case["trades"]):
        trade(day, price, at(9, 15) + n * MIN + 30_000)
    day.clock(at(9, 15) + len(case["trades"]) * MIN + 5_000)
    got = [[fire.candle, WAYS[fire.direction], fire.value / 100] for fire in day.fires]
    assert got == case["fires"]


@pytest.mark.parametrize("case", VECTORS["break"], ids=[v["id"] for v in VECTORS["break"]])
def test_a_break_vector_as_a_recording(case):
    """The replay check over the same day, given its day candles: the same breaks. Without them
    a high or a low is never told; the previous close comes with every tick."""
    fields = {"frequency": case["frequency"]} if "frequency" in case else {}
    one = alert_of(case, **fields)
    ticks = []
    for n, price in enumerate(case["trades"]):
        now = at(9, 15) + n * MIN
        ticks.append((KEY, now, {"key": KEY, "ltp": price, "ltt": now, "ltq": n + 1,
                                 "ts_recv": now, "cp": case["previous"][2]}))  # fmt: skip
    found = sessions.sessions_of(DAY, trading_day=True)
    reads = {(KEY, 0): day_candle(*case["previous"])}
    out, _ = check.judge_day(ticks, [one], DAY, found=found, previous=20261207, reads=reads)
    fires = [item.fire for item in out if item.fire is not None]
    assert [[(f.at - at(9, 15)) // MIN, WAYS[f.direction], f.value / 100] for f in fires] == (
        case["fires"])  # fmt: skip
    blind, _ = check.judge_day(ticks, [one], DAY, found=found, previous=20261207)
    without = [item.fire for item in blind if item.fire is not None]
    assert len(without) == (len(case["fires"]) if case["what"] == "close" else 0)


# ---- which day is the previous one -------------------------------------------------------------


def test_on_a_monday_it_is_fridays_and_after_a_holiday_the_day_before_it():
    """Nothing here knows a holiday: the previous session is the calendar's (market.previous),
    and the day candle has to be that day's."""
    monday, friday = date(2026, 12, 14), date(2026, 12, 11)
    one = alert(HIGH, "prev_day", set_at=at(9, 0, day=monday))
    day = Day(one, day=monday, previous=friday)
    rows = [day_row(date(2026, 12, 10), 95, 120, 80), day_row(friday, 95, 100, 90)]
    day.give(KEY, 0, read(rows, minutes=0, count=1, today=monday, previous=friday))
    day.close = 95
    (out,) = trade(day, 100.05, at(9, 15, day=monday))
    title, detail = words.describe(one, out.fire, monday)
    assert (title, detail) == ("TATAMOTORS opened above Fri 11 Dec's high ₹100.00",
                               "first price ₹100.05")  # fmt: skip
    assert day.book.today_words(one, day.market(at(9, 16, day=monday)), monday) == (
        "Today's level: ₹100.00, Fri 11 Dec's high")  # fmt: skip


def test_a_session_the_calendar_does_not_list_is_named_by_its_own_day():
    """A special Saturday missing from the day files: the calendar says Friday, the history's
    last day candle is Saturday's. The level is Saturday's, and so are the words."""
    monday, saturday, friday = date(2026, 12, 14), date(2026, 12, 12), date(2026, 12, 11)
    one = alert(HIGH, "prev_day", set_at=at(9, 0, day=monday))
    day = Day(one, day=monday, previous=friday)
    rows = [day_row(friday, 95, 100, 90), day_row(saturday, 96, 104, 93)]
    day.give(KEY, 0, read(rows, minutes=0, count=1, today=monday, previous=friday))
    day.close = 96
    assert trade(day, 100.05, at(9, 15, day=monday)) == [], "Friday's high is not the level"
    (out,) = trade(day, 104.05, at(9, 16, day=monday))
    assert words.describe(one, out.fire, monday) == (
        "TATAMOTORS broke Sat 12 Dec's high ₹104.00", "now ₹104.05")  # fmt: skip
    assert day.book.today_words(one, day.market(at(9, 17, day=monday)), monday) == (
        "Today's level: ₹104.00, Sat 12 Dec's high")  # fmt: skip
    # the day after such a session that is the calendar day before: "yesterday's"
    sunday = date(2026, 12, 13)
    two = alert({"what": "low"}, "prev_day", set_at=at(9, 0, day=sunday))
    special = Day(two, day=sunday, previous=friday)
    special.give(KEY, 0, read(rows, minutes=0, count=1, today=sunday, previous=friday))
    special.close = 96
    (out,) = trade(special, 92.95, at(9, 15, day=sunday))
    assert words.describe(two, out.fire, sunday)[0] == (
        "TATAMOTORS opened below yesterday's low ₹93.00")  # fmt: skip


def test_an_older_day_candle_is_never_taken_for_the_previous_days():
    rows = [day_row(date(2026, 12, n), 95, 100, 90) for n in (2, 3, 4)]  # Monday's is not in yet
    with pytest.raises(ValueError, match="not in the history yet"):
        read(rows, minutes=0, count=1)


def test_todays_own_candle_is_never_the_level():
    """A read inside the session: the history's own row for today, if it has one, is left out."""
    rows = [day_row(BEFORE, 95, 100, 90), day_row(DAY, 97, 130, 60)]
    one = alert(HIGH, "prev_day")
    day = Day(one)
    day.give(KEY, 0, read(rows, minutes=0, count=1, now=at(10, 0)))
    assert day.book.today_words(one, day.market(at(10, 0)), DAY) == (
        "Today's level: ₹100.00, yesterday's high")  # fmt: skip


# ---- waiting, and what it cannot judge ---------------------------------------------------------


def test_until_its_day_candle_is_read_it_waits_in_words_and_never_fires():
    one = alert(HIGH, "prev_day")
    day = Day(one)
    day.close = 95
    now = at(9, 15)
    assert words.note_words(clockless(day, one, now)) == "Waiting for the previous day's candle"
    (note,) = trade(day, 105, now)
    assert note.fire is None and card(day) == "Waiting for the previous day's candle"
    assert day.book.today_words(one, day.market(now), DAY) is None
    day.give(KEY, 0, day_candle(100, 90, 95, now=at(9, 40)))
    assert day.book.candles_read(KEY) == [1] and card(day) is None
    out = [o for o in trade(day, 106, at(9, 40, 20)) if o.fire is not None]
    assert words.describe(one, out[0].fire, DAY) == (
        "TATAMOTORS broke yesterday's high ₹100.00", "now ₹106.00 · first checked at 09:40")  # fmt: skip


def clockless(day: Day, one: spec.Alert, now: int):
    """What the card says before any trade (Book.unread)."""
    from sudarshan.alerts.market.engine import Reason

    return Reason(day.book.unread(one, day.market(now)), None)


def test_a_split_the_history_was_not_adjusted_for_is_not_judged():
    """1:2 this morning: yesterday's low of 780 is another price's, and today opens at 400."""
    one = alert({"what": "low"}, "prev_day")
    day = Day(one)
    day.give(KEY, 0, day_candle(812, 780, 800))
    day.close = 400  # the exchange's own previous close, adjusted
    trade(day, 401, at(9, 15))
    trade(day, 398, at(9, 16))
    assert day.fires == []
    assert card(day) == ("Not checked today: the previous day's candle does not match today's "
                         "previous close, as after a split or a bonus")  # fmt: skip


def test_a_stock_without_a_previous_close_is_not_judged_until_one_comes():
    one = alert(HIGH, "prev_day")
    day = day_of(one)
    day.trade(101, at(9, 15))
    assert card(day) == "Waiting for the previous close" and day.fires == []
    out = [o for o in trade(day, 101, at(9, 16)) if o.fire is not None]
    assert len(out) == 1


def test_a_future_is_not_compared_with_its_settlement_price():
    """A contract's previous close is its settlement price, far from a thin contract's last trade:
    only a stock's is held against the history."""
    one = alert(HIGH, "prev_day", instrument=FUTURE)
    day = day_of(one, (25100, 24800, 24900))
    (out,) = [o for o in day.trade(25100.1, at(9, 15), FUTURE["instrument_key"], cp=20000)
              if o.fire is not None]  # fmt: skip
    assert words.line(one, out.fire, DAY).startswith(
        "Alert: NIFTY 29 DEC FUT opened above yesterday's high ₹25,100.00: first price ₹25,100.10")


# ---- set, edited, paused, restarted ------------------------------------------------------------


def test_a_break_seen_by_the_page_before_the_alert_was_set_is_taken_from_the_snapshot():
    """Set at 10:00 under the high: the snapshot seeds its side, so the very next trade above it
    is a break; set over the high, the snapshot says it was broken already."""
    for last, fires in ((99, 1), (101, 0)):
        one = alert(HIGH, "prev_day", set_at=at(10, 0))
        day = day_of(one)
        frame = {"key": KEY, "ltp": last, "ltt": at(9, 59, 58), "ts_recv": at(9, 59, 58), "cp": 95}
        assert day.book.seed(1, frame, day.market(at(10, 0))) is True
        trade(day, 102, at(10, 0, 5))
        assert len(day.fires) == fires


def test_an_alert_set_before_the_open_is_never_seeded_so_a_restart_still_tells_the_break():
    """The service was down from the open to noon and the high broke at 10:00: told at noon, with
    the pause named, not taken as already seen."""
    one = alert(HIGH, "prev_day", set_at=at(18, 0, day=date(2026, 12, 4)))
    day = day_of(one)
    day.book.put(one, clock_state(day, one))
    day.pauses = (clock.Pause(at(9, 15), at(12, 0), "service"),)
    frame = {"key": KEY, "ltp": 101, "ltt": at(12, 0), "ts_recv": at(12, 0), "cp": 95}
    assert day.book.seed(1, frame, day.market(at(12, 0))) is False
    (out,) = [o for o in trade(day, 101.5, at(12, 0, 5)) if o.fire is not None]
    assert words.line(one, out.fire, DAY) == (
        "Alert: TATAMOTORS broke yesterday's high ₹100.00: now ₹101.50 (NSE) "
        "(seen after a pause in market alerts, 09:15 to 12:00)")  # fmt: skip


def test_one_never_judged_before_is_not_taken_as_already_broken_at_a_start_after_the_open():
    """Set last evening, the service started at noon with a snapshot above the high: the snapshot
    does not seed a side, so the next trade is told."""
    one = alert(HIGH, "prev_day", set_at=at(18, 0, day=BEFORE))
    day = day_of(one)
    frame = {"key": KEY, "ltp": 101, "ltt": at(11, 59), "ts_recv": at(11, 59), "cp": 95}
    assert day.book.seed(1, frame, day.market(at(12, 0))) is False
    trade(day, 101.5, at(12, 0, 5))
    assert len(day.fires) == 1


def clock_state(day: Day, one: spec.Alert):
    """What market.db kept of it from the session before."""
    from sudarshan.alerts.market.engine import State

    return State(sessions.day_key(BEFORE), -1, 9500, at(15, 29, day=BEFORE))


def test_an_open_nobody_watched_is_not_called_the_open():
    """Never judged before (set last evening), and the feed was down until 09:40."""
    one = alert(HIGH, "prev_day", set_at=at(18, 0, day=BEFORE))
    day = day_of(one)
    day.pauses = (clock.Pause(at(9, 10), at(9, 40)),)
    (out,) = [o for o in trade(day, 101, at(9, 40, 2)) if o.fire is not None]
    assert words.describe(one, out.fire, DAY) == (
        "TATAMOTORS broke yesterday's high ₹100.00", "now ₹101.00 · first checked at 09:40")  # fmt: skip


def test_the_level_is_the_sessions_own_and_yesterdays_state_starts_again():
    """The same alert, still Active on Wednesday: Tuesday's high, not Monday's."""
    one = alert(HIGH, "prev_day")
    day = day_of(one)
    trade(day, 101, at(9, 15))
    trade(day, 108, at(11, 0))
    assert len(day.fires) == 1  # once a day
    wednesday = date(2026, 12, 9)
    day.day, day.previous, day.close = wednesday, DAY, 107
    stale = trade(day, 109, at(9, 15, day=wednesday))
    assert [o.fire for o in stale] == [None] and card(day) == "Waiting for the previous day's candle"
    rows = [day_row(BEFORE, 95, 100, 90), day_row(DAY, 107, 110, 94)]
    day.give(KEY, 0, read(rows, minutes=0, count=1, today=wednesday, previous=DAY,
                          now=at(9, 16, day=wednesday)))  # fmt: skip
    trade(day, 109.5, at(9, 17, day=wednesday))
    assert len(day.fires) == 1  # above Monday's high, not Tuesday's
    trade(day, 110.05, at(9, 18, day=wednesday))
    assert len(day.fires) == 2 and day.fires[1].figure[0] == 11000


# ---- the closing auction, an index -------------------------------------------------------------


def test_the_closing_auctions_price_can_break_it_and_says_so():
    one = alert(HIGH, "prev_day")
    day = day_of(one, cas=[KEY])
    trade(day, 99, at(15, 10), vtt=1000)
    out = trade(day, 100.2, at(15, 32), vtt=9000)
    (fire,) = [o.fire for o in out if o.fire is not None]
    assert fire.auction and words.describe(one, fire, DAY) == (
        "TATAMOTORS broke yesterday's high ₹100.00 in the closing auction",
        "closing auction price ₹100.20")  # fmt: skip


def test_an_index_is_told_in_points():
    one = alert({"what": "close", "direction": "either"}, "prev_day", instrument=INDEX,
                frequency="at_close", candle="day")  # fmt: skip
    day = Day(one)
    for price, when in ((25900, at(9, 15)), (26010.35, at(15, 29))):
        day.trade(price, when, INDEX["instrument_key"], cp=26000)
    out = day.clock(at(15, 45, 6))
    (fire,) = [o.fire for o in out if o.fire is not None]
    assert words.describe(one, fire, DAY) == (
        "NIFTY ended the day's trading above yesterday's close 26,000.00",
        "last trade 26,010.35 (09:15 to 15:30)")  # fmt: skip


# ---- the words ---------------------------------------------------------------------------------


@pytest.mark.parametrize("params, fields, prices, title, detail", [
    (HIGH, {}, (99, 100.55), "TATAMOTORS broke yesterday's high ₹100.00", "now ₹100.55"),
    ({"what": "low"}, {}, (91, 89.5), "TATAMOTORS broke yesterday's low ₹90.00", "now ₹89.50"),
    ({"what": "low"}, {}, (88,), "TATAMOTORS opened below yesterday's low ₹90.00",
     "first price ₹88.00"),
    ({"what": "close", "direction": "above"}, {}, (94, 95.5),
     "TATAMOTORS crossed above yesterday's close ₹95.00", "now ₹95.50"),
    (HIGH, {"frequency": "at_close", "candle": 15}, (99, 100.55),
     "TATAMOTORS 15-min candle closed above yesterday's high ₹100.00",
     "close ₹100.55 (09:15 to 09:30)"),
])  # fmt: skip
def test_the_words_of_each_check(params, fields, prices, title, detail):
    one = alert(params, "prev_day", **fields)
    day = day_of(one)
    for n, price in enumerate(prices):
        trade(day, price, at(9, 15) + n * MIN)
    day.clock(at(9, 30, 5))
    (fire,) = day.fires
    assert words.describe(one, fire, DAY) == (title, detail)
    value, level = words.amounts(one, fire)
    assert value.endswith(f"{prices[-1]:.2f}")
    assert level == title.rsplit(" ", 1)[1]


def test_the_card_words():
    said = {
        "Breaks the previous day's high": HIGH,
        "Breaks the previous day's low": {"what": "low"},
        "Crosses above the previous close": {"what": "close", "direction": "above"},
        "Crosses the previous close": {"what": "close", "direction": "either"},
    }
    for condition, params in said.items():
        assert words.condition(alert(params, "prev_day")) == condition
    assert words.meta(alert(HIGH, "prev_day"), DAY).startswith("Once a day")


# ---- what is saved, and what is refused --------------------------------------------------------


def test_the_defaults():
    one = alert(HIGH, "prev_day")
    assert (one.frequency, one.candle_min, one.cooldown_ms) == ("per_candle", 0, 0)
    assert (one.cond.mode, one.cond.feed, prev_day.needs(one)) == ("reach", "ltpc", (0, 1))
    close = alert({"what": "close", "direction": "above"}, "prev_day")
    assert close.cond.mode == "cross" and prev_day.needs(close) is None  # no reading at all


@pytest.mark.parametrize("params, field, message", [
    ({}, "what", "Pick the previous day's high, its low or its close."),
    ({"what": "open"}, "what", "Pick the previous day's high, its low or its close."),
    ({"what": "close"}, "direction", "Pick the way: crosses above, crosses below or either way."),
])  # fmt: skip
def test_what_is_refused(params, field, message):
    with pytest.raises(spec.SpecError) as refused:
        alert(params, "prev_day")
    assert (refused.value.field, refused.value.message) == (field, message)
