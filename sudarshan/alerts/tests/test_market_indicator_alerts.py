"""Indicator alerts (M10.2 type 3, kind indicator) in the engine: the crossings of the golden
vectors (vectors/indicators.json, group cross), judged only at the candle's close; the first
candle of a day; the waiting words; a pause; the closing auction; what is saved or refused; and
the lines the owner reads."""

from __future__ import annotations

import json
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
    minute_rows,
    read,
    row,
    weekdays_before,
)

from sudarshan.alerts.market import check, clock, engine, sessions, spec, words
from sudarshan.alerts.market.grain import Grain
from sudarshan.alerts.market.kinds import indicator

VECTORS = json.loads((Path(__file__).parent / "vectors" / "indicators.json").read_text("utf-8"))
KEY = SHARE["instrument_key"]
EMA = {"what": "price_ema", "direction": "above", "length": 3}
RSI = {"what": "rsi", "direction": "above", "length": 2, "level": "70"}
MIN = 60_000


def day_of(one: spec.Alert, closes, minutes: int = 15, **more) -> Day:
    """A day with ``closes`` closed behind it."""
    day = Day(one, **more)
    rows = minute_rows(minutes, closes, segment=one.segment)
    day.give(one.key, minutes, read(rows, minutes=minutes, segment=one.segment))
    return day


def candles(day: Day, closes, key: str = KEY, minutes: int = 15) -> None:
    """One trade a minute before each candle's end, at its close; the clock after the last."""
    for n, close in enumerate(closes):
        day.trade(close, at(9, 15) + (n + 1) * minutes * MIN - 60_000, key)
    day.clock(at(9, 15) + len(closes) * minutes * MIN + 5_000)


def card(day: Day, now: int = 0, id_: int = 1) -> str | None:
    reason = day.book.waiting_reason(id_, now)
    return None if reason is None else words.note_words(reason)


# ---- the crossings -----------------------------------------------------------------------------


@pytest.mark.parametrize("case", VECTORS["cross"], ids=[v["id"] for v in VECTORS["cross"]])
def test_a_crossing_vector(case):
    names = ("what", "direction", "length", "slow", "level")
    one = alert({name: case[name] for name in names if name in case})
    count, close = case["history"]
    day = day_of(one, [close] * count)
    candles(day, case["today"])
    ways, times = {1: "up", -1: "down"}, 1 if case["what"] == "rsi" else 100
    got = [[fire.candle, ways[fire.direction], round(fire.figure[1] / times, 4),
            round(fire.figure[2] / times, 4)] for fire in day.fires]  # fmt: skip
    assert got == case["fires"]


@pytest.mark.parametrize("case", VECTORS["cross"], ids=[v["id"] for v in VECTORS["cross"]])
def test_a_crossing_vector_as_a_recording(case):
    """The replay check over the same day, its own timer closing the candles, given the candles
    before it: the same crossings."""
    names = ("what", "direction", "length", "slow", "level")
    one = alert({name: case[name] for name in names if name in case})
    count, close = case["history"]
    ticks = []
    for n, price in enumerate(case["today"]):
        when = at(9, 15) + n * 15 * MIN
        for second, seen in ((5, price + 3), (400, price - 3), (890, price)):
            now = when + second * 1000
            ticks.append((KEY, now, {"key": KEY, "ltp": seen, "ltt": now, "ltq": len(ticks) + 1,
                                     "ts_recv": now}))  # fmt: skip
    found = sessions.sessions_of(DAY, trading_day=True)
    reads = {(KEY, 15): read(minute_rows(15, [close] * count), minutes=15)}
    told, _ = check.judge_day(ticks, [one], DAY, found=found, previous=20261207, reads=reads)
    fires = [item.fire for item in told if item.fire is not None]
    assert [(f.candle, f.direction) for f in fires] == [
        (n, {"up": 1, "down": -1}[way]) for n, way, *_ in case["fires"]]  # fmt: skip
    blind, _ = check.judge_day(ticks, [one], DAY, found=found, previous=20261207)
    assert [item for item in blind if item.fire is not None] == []  # with no history: never told


def test_nothing_is_judged_inside_the_candle():
    """The price spends the candle far above the EMA and closes below it: no alert."""
    day = day_of(alert(EMA), [100] * 12)
    for minute, price in ((16, 99), (18, 140), (25, 150), (29, 98)):
        assert day.trade(price, at(9, minute)) == []
    assert day.clock(at(9, 30, 5)) == [] and day.fires == []
    assert day.book.state(1).side == -1


def test_it_is_told_by_the_first_trade_after_the_close_or_five_seconds_after_it():
    day = day_of(alert(EMA), [100] * 12)
    day.trade(101, at(9, 29, 58))
    assert day.clock(at(9, 30, 4)) == []
    (out,) = day.clock(at(9, 30, 5))
    assert out.fire.trade_time == at(9, 29, 58) and out.fire.span == (at(9, 15), at(9, 30))
    assert out.status is None  # it stays Active for the next crossing
    day = day_of(alert(EMA), [100] * 12)
    day.trade(101, at(9, 29, 58))
    (out,) = day.trade(90, at(9, 30, 1))  # the next candle's first trade: not in the figures
    assert out.fire.figure == (10100, 10100.0, 10050.0)


def test_the_days_first_candle_is_compared_with_the_last_one_of_the_day_before():
    """As a chart has it: yesterday closed below the EMA, the first candle above it."""
    day = day_of(alert(EMA), [100] * 11 + [96])
    candles(day, [101])
    (fire,) = day.fires
    assert fire.candle == 0 and fire.figure[2] == 9950.0  # (100 + 96) / 2 = 98, then 99.5
    above = day_of(alert(EMA), [100] * 11 + [104])  # already above yesterday: no crossing
    candles(above, [105])
    assert above.fires == []


def test_once_stops_after_its_first_crossing_and_keeps_its_candle():
    one = alert(EMA, frequency="once", candle=5)
    assert (one.frequency, one.candle_min, one.at_close) == ("once", 5, True)
    day = day_of(one, [100] * 12, minutes=5)
    candles(day, [99, 101, 99, 103], minutes=5)
    (fire,) = day.fires
    assert fire.candle == 1 and fire.claim == "1:v1:once"
    assert [out.status for out in day.told if out.fire] == ["stopped"]


def test_an_alert_set_inside_a_candle_judges_that_candle():
    one = alert(EMA, set_at=at(10, 20))
    day = Day(one)
    rows = minute_rows(15, [100] * 12) + [
        row(at(9, 15) + n * 15 * MIN, close) for n, close in enumerate([100, 99, 99, 99, 99])]  # fmt: skip
    day.give(KEY, 15, read(rows, minutes=15, now=at(10, 21)))
    assert day.trade(102, at(10, 25)) == []
    (out,) = day.clock(at(10, 30, 5))
    assert out.fire.span == (at(10, 15), at(10, 30)) and out.fire.found_later is None


# ---- waiting -------------------------------------------------------------------------------------


def test_until_its_candles_are_read_it_waits_in_words_and_never_fires():
    one = alert(EMA)
    day = Day(one)
    (out,) = day.trade(140, at(9, 16))
    assert (out.note.code, out.fire) == (indicator.WAITING_CANDLES, None)
    assert card(day) == "Waiting for enough candles"
    assert day.book.unread(one, day.market(at(9, 17))) == indicator.WAITING_CANDLES
    day.trade(150, at(9, 29))
    assert day.clock(at(9, 30, 5)) == []
    day.give(KEY, 15, read(minute_rows(15, [100] * 12) + [row(at(9, 15), 150)], minutes=15,
                           now=at(9, 31, 1)))  # fmt: skip
    assert day.book.candles_read(KEY) == [1] and card(day) is None
    assert day.trade(151, at(9, 32)) == []  # judged from here on
    assert day.book.unread(one, day.market(at(9, 33))) is None


def test_the_card_counts_the_candles_and_says_when_the_wait_is_over():
    """EMA 3 needs nine closed candles; eight are there."""
    day = Day(alert(EMA))
    rows = minute_rows(15, [100] * 8)
    day.give(KEY, 15, read(rows, minutes=15, asked=DAY.replace(day=2)))
    day.trade(100, at(9, 16))
    assert card(day) == "Waiting for enough candles: 8 of the 9 it needs so far"
    (out,) = day.trade(101, at(9, 31))  # the 09:15 candle is the ninth
    assert out.note.code == "ready" and card(day) is None


def test_an_instrument_listed_since_needs_only_what_a_chart_would():
    day = Day(alert(EMA))
    day.give(KEY, 15, read(minute_rows(15, [100] * 4), minutes=15))  # asked 30 days back
    assert day.trade(100, at(9, 16)) == [] and card(day) is None
    short = Day(alert(EMA | {"length": 50}))
    short.give(KEY, 15, read(minute_rows(15, [100] * 4), minutes=15))
    short.trade(100, at(9, 16))
    assert card(short) == "Waiting for enough candles: 4 of the 51 it needs so far"


def test_a_split_the_history_was_not_adjusted_for_is_not_judged():
    """1:2 today: Upstox's previous close is 50, the history's last close 100."""
    day = day_of(alert(EMA | {"direction": "below"}), [100] * 12)
    day.trade(50, at(9, 16), cp=50.0)
    assert card(day) == (
        "Not checked: its earlier candles do not match today's previous close, as after a split "
        "or a bonus. They are read again on the next trading day"
    )
    assert day.clock(at(9, 30, 5)) == [] and day.fires == []
    near = day_of(alert(EMA), [100] * 12)
    near.trade(99, at(9, 16), cp=101.2)  # the official close is not the last trade
    assert card(near) is None
    contract = day_of(alert(EMA, instrument=FUTURE), [100] * 12)
    contract.trade(50, at(9, 16), FUTURE["instrument_key"], cp=50.0)
    assert card(contract) is None  # a contract may move this far


def test_an_edit_of_its_note_does_not_make_it_wait_again():
    one = alert(EMA)
    day = day_of(one, [100] * 12)
    day.trade(99, at(9, 16))
    day.book.put(one)
    assert day.trade(99.5, at(9, 17)) == [] and card(day) is None


# ---- a pause -------------------------------------------------------------------------------------


def test_a_candle_a_pause_touched_is_not_judged_and_the_next_says_so():
    """10:01 to 10:16 not seen. The 10:00 and 10:15 candles are not judged; the crossing the
    10:00 candle made is told at 10:45, against the last judged close, marked with the pause."""
    day = day_of(alert(EMA), [100] * 12)
    candles(day, [99, 99, 99])  # to 10:00, below
    gap = clock.Pause(at(10, 1), at(10, 16))
    day.pauses = (gap,)
    assert day.trade(104, at(10, 17))[0].note.code == indicator.WAITING_CANDLES
    rows = minute_rows(15, [100] * 12) + [row(at(9, 15) + n * 15 * MIN, close)
                                          for n, close in enumerate([99, 99, 99, 103, 104])]  # fmt: skip
    day.give(KEY, 15, read(rows, minutes=15, now=at(10, 17, 30)))
    day.trade(104, at(10, 20))
    (out,) = day.clock(at(10, 30, 5))
    assert (out.fire, out.note.code) == (None, engine.NOT_CHECKED)
    assert words.note_words(out.note) == (
        "Not checked: the price feed paused during the 10:15 candle"
    )
    day.trade(105, at(10, 40))
    (out,) = day.clock(at(10, 45, 5))
    assert out.fire.found_later == (at(10, 1), at(10, 16))
    line = words.line(day.alerts[1], out.fire, DAY)
    assert line.endswith("(10:30 to 10:45) (NSE) (seen after a pause in market alerts, 10:01 to "
                         "10:16)")  # fmt: skip


# ---- the last candle of a day --------------------------------------------------------------------


def test_the_day_candle_is_judged_at_the_days_close():
    days = weekdays_before(DAY, 12)
    rows = [day_row(day, 25_000) for day in days]
    one = alert(EMA, instrument=INDEX, candle="day")
    day = Day(one)
    day.give(one.key, 0, read(rows, minutes=0, segment="NSE_INDEX"))
    day.trade(24_900, at(11, 0), one.key)
    day.trade(25_100, at(15, 29, 58), one.key)
    assert day.clock(at(15, 30, 5)) == []  # its closing value may still come (from 7 Dec 2026)
    day.trade(25_102.35, at(15, 44), one.key)
    (out,) = day.clock(at(15, 45, 5))
    assert words.line(one, out.fire, DAY) == (
        "Alert: NIFTY ended the day above EMA 3: last trade 25,102.35, EMA 3 25,051.18 (index)"
    )
    assert words.meta(one, DAY).startswith("At the day's close")


def test_a_stock_that_closes_by_auction_is_judged_on_the_auctions_price():
    one = alert(EMA)
    day = day_of(one, [100] * 12, cas=(KEY,))
    day.trade(99, at(15, 29, 50), vtt=1000)
    assert day.clock(at(15, 30, 5)) == []
    (out,) = day.trade(103, at(15, 38, 30), vtt=9000)
    assert out.fire.auction and out.fire.span == (at(15, 15), at(15, 30))
    assert words.line(one, out.fire, DAY) == (
        "Alert: TATAMOTORS 15-min candle closed above EMA 3: closing auction price ₹103.00, EMA 3 "
        "₹101.50 (15:15 to 15:30) (NSE)"
    )


# ---- the words -----------------------------------------------------------------------------------


@pytest.mark.parametrize("params, closes, title, detail, amounts", [
    (EMA, [99, 101], "TATAMOTORS 15-min candle closed above EMA 3",
     "close ₹101.00, EMA 3 ₹100.25 (09:30 to 09:45)", ("₹101.00", "₹100.25")),
    ({"what": "ema_ema", "direction": "above", "length": 2, "slow": 4}, [106],
     "TATAMOTORS EMA 2 crossed above EMA 4 on the 15-min candle",
     "EMA 2 ₹104.00, EMA 4 ₹102.40, close ₹106.00 (09:15 to 09:30)", ("₹104.00", "₹102.40")),
    (RSI, [99, 100, 101], "TATAMOTORS RSI 2 crossed above 70 on the 15-min candle",
     "RSI 85.71, close ₹101.00 (09:45 to 10:00)", ("85.71", "70")),
])  # fmt: skip
def test_the_words_of_each_check(params, closes, title, detail, amounts):
    one = alert(params)
    day = day_of(one, [100] * 12)
    candles(day, closes)
    (fire,) = day.fires
    assert words.describe(one, fire, DAY) == (title, detail)
    assert words.amounts(one, fire) == amounts


def test_the_card_words():
    assert words.condition(alert(EMA)) == "Price crosses above EMA 3 on 15-min candles"
    two = {"what": "ema_ema", "direction": "either", "length": 9, "slow": 21}
    assert words.condition(alert(two, candle=5)) == "EMA 9 crosses EMA 21 on 5-min candles"
    day = alert({"what": "rsi", "direction": "below", "level": "30"}, candle="day")
    assert words.condition(day) == "RSI 14 crosses below 30 on day candles"
    assert words.meta(alert(EMA, candle=60), DAY).startswith("At 60-min candle close")
    once = alert(EMA, candle=60, frequency="once")
    assert words.meta(once, DAY).startswith("Once, at a 60-min candle's close")
    assert words.meta(alert(EMA, candle="day", frequency="once"), DAY).startswith(
        "Once, at the day's close"
    )


# ---- saved or refused ----------------------------------------------------------------------------


def refusal(params, instrument=SHARE, **fields) -> tuple[str, str]:
    with pytest.raises(spec.SpecError) as caught:
        alert(params, instrument=instrument, **fields)
    return caught.value.field, caught.value.message


def test_the_defaults():
    one = alert({"direction": "above"})
    assert one.params == {"what": "price_ema", "direction": "above", "length": 20}
    assert (one.frequency, one.candle_min, one.cooldown_ms) == ("at_close", 15, 0)
    assert alert({"what": "ema_ema", "direction": "above"}).params["slow"] == 21
    typed = alert({"what": "rsi", "direction": "above", "level": 70}).params
    assert (typed["length"], typed["level"]) == (14, "70")
    assert one.cond.feed == "ltpc"  # the last price and the previous close are all it reads
    for instrument in (INDEX, FUTURE):
        assert alert({"direction": "above"}, instrument=instrument).kind == "indicator"


@pytest.mark.parametrize("params, fields, field, message", [
    ({"what": "macd", "direction": "above"}, {}, "what",
     "Pick what to watch: the price and an EMA, two EMAs, or the RSI."),
    ({}, {}, "direction", "Pick the way: crosses above, crosses below or either way."),
    (EMA | {"length": 1}, {}, "length", "Pick an EMA length from 2 to 200 candles."),
    (EMA | {"length": "20"}, {}, "length", "Pick an EMA length from 2 to 200 candles."),
    (EMA | {"length": True}, {}, "length", "Pick an EMA length from 2 to 200 candles."),
    ({"what": "ema_ema", "direction": "above", "length": 21, "slow": 21}, {}, "length",
     "The first EMA must be the shorter one: give it a smaller length than the second."),
    ({"what": "ema_ema", "direction": "above", "slow": 201}, {}, "slow",
     "Pick the second EMA's length from 2 to 200 candles."),
    (RSI | {"length": 51}, {}, "length", "Pick an RSI length from 2 to 50 candles."),
    (RSI | {"level": "0.5"}, {}, "level", "Enter the RSI level, from 1 to 99."),
    (RSI | {"level": "seventy"}, {}, "level", "Enter the RSI level, from 1 to 99."),
    (RSI | {"level": None}, {}, "level", "Enter the RSI level, from 1 to 99."),
    (EMA, {"candle": 30}, "candle", "Pick a candle of 5, 15 or 60 minutes, or Day."),
    (EMA, {"candle": 30, "frequency": "once"}, "candle",
     "Pick a candle of 5, 15 or 60 minutes, or Day."),
    (EMA, {"frequency": "every_time"}, "frequency",
     "An indicator is judged when its candle closes: choose At candle close or Once."),
    (EMA, {"frequency": "per_candle", "candle": "day"}, "frequency",
     "An indicator is judged when its candle closes: choose At candle close or Once."),
])  # fmt: skip
def test_what_is_refused(params, fields, field, message):
    assert refusal(params, **fields) == (field, message)


#: The service's params from the text the phone's form holds (its indicatorParams, in Python).
TYPED = {"price_ema": {"length": "length"}, "ema_ema": {"length": "fast", "slow": "slow"},
         "rsi": {"length": "rsi", "level": "level"}}  # fmt: skip


@pytest.mark.parametrize("case", VECTORS["typed"], ids=[v["id"] for v in VECTORS["typed"]])
def test_what_the_form_sends_is_what_is_saved_or_refused_in_the_same_words(case):
    own = case["own"]
    params = {"what": own["what"], "direction": "above"}
    for field, text in TYPED[own["what"]].items():
        typed = own[text].strip()
        params[field] = int(typed) if field != "level" and typed.isdigit() else typed
    if "params" in case:
        assert indicator.check(params, "NSE_EQ", Grain.of("0.05")) == case["params"]
        return
    with pytest.raises(spec.SpecError) as refused:
        indicator.check(params, "NSE_EQ", Grain.of("0.05"))
    assert {refused.value.field: refused.value.message} == case["refused"]


def test_how_many_candles_it_asks_for():
    assert indicator.needs(alert(EMA | {"length": 200}, candle=5)) == (5, 1000)
    assert indicator.needs(alert({"what": "ema_ema", "direction": "above"})) == (15, 105)
    assert indicator.needs(alert(RSI | {"length": 14}, candle="day")) == (0, 140)


def test_the_candle_is_the_condition_so_a_new_one_starts_the_alert_again():
    row_ = {"kind": "indicator", "params": EMA, "frequency": "once", "candle_min": 15,
            "instrument_key": KEY}  # fmt: skip
    assert spec.changes_condition(row_, row_ | {"candle_min": 5})
    assert BEFORE < DAY
