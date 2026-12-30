"""The pure half of order flow: pictures to bars, by the hand-worked cases in vectors/pictures.json
and by adding up a day of invented ones (D17)."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from sudarshan.autologin.schedule import IST
from sudarshan.flow import count
from sudarshan.flow.count import MINUTE_MS, Bar, Count
from sudarshan.flow.engine import wire
from sudarshan.flow.rows import pack, paise, row_for, row_of, unpack

VECTORS = json.loads((Path(__file__).parent / "vectors" / "pictures.json").read_text("utf-8"))
DAY = date.fromisoformat(VECTORS["day"])
MIDNIGHT = int(datetime(DAY.year, DAY.month, DAY.day, tzinfo=IST).timestamp()) * 1000


def ms(clock: str) -> int:
    """'09:15', '09:15:00.200' on the vectors' day, as epoch milliseconds."""
    hours, minutes, seconds = (clock + ":0" if clock.count(":") == 1 else clock).split(":")
    return MIDNIGHT + round((int(hours) * 3600 + int(minutes) * 60 + float(seconds)) * 1000)


def clock(at: int) -> str:
    return (datetime.fromtimestamp(at / 1000, IST)).strftime("%H:%M:%S.%f")[:-3]


def frame(step: dict) -> dict:
    """A picture of a case as the feed's bus carries it."""
    at = ms(step["t"])
    traded = step.get("lt")
    ltt = (
        at - 100
        if traded is None
        else MIDNIGHT - 3_600_000
        if traded == "yesterday"
        else ms(traded)
    )
    out = {"key": "NSE_FO|1", "ltp": step["p"], "ltt": ltt, "ltq": step.get("q", 0),
           "bid": step["b"], "ask": step["a"], "vtt": step["v"], "ts_recv": at}  # fmt: skip
    if "candle" in step:
        own = dict(step["candle"])
        out["ohlc_1m"] = {**own, "ts": ms(own.pop("m")), "close": own["open"], "vol": 1}
    return out


def fresh(case: dict) -> Count:
    start, end = (ms(each) for each in case["session"])
    return Count(start, end, midnight_ms=MIDNIGHT, row_at=lambda price: paise(case["row"]))


def plain(start: int, end: int) -> Count:
    return Count(start, end, midnight_ms=MIDNIGHT, row_at=lambda price: 500)


def run(case: dict) -> tuple[Count, list[Bar], list[count.Gap]]:
    counting, closed, gaps = fresh(case), [], []
    for step in case["pictures"]:
        if "cut" in step:
            counting.cut(step["cut"])
        elif "clock" in step:
            due = counting.close_due(ms(step["clock"]))
            closed += [due] if due else []
        elif "restart" in step:
            kept, row, bar, done = counting.mark(), counting.row, counting.bar, counting.done
            counting = fresh(case)
            counting.resume(kept, row, bar, done, "restart")
        else:
            taken = counting.take(frame(step))
            closed += taken.closed
            gaps += [taken.gap] if taken.gap else []
    return counting, closed, gaps


def told(bar: Bar, row: int) -> dict:
    cells = [[number * row / 100, *bar.cells[number]] for number in sorted(bar.cells)]
    return {"m": clock(bar.start_ms)[:5], "ohlc": [bar.o / 100, bar.h / 100, bar.l / 100, bar.c / 100],
            "buy": bar.buy, "sell": bar.sell, "unjudged": bar.unjudged, "cells": cells}  # fmt: skip


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda case: case["name"])
def test_pictures_to_bars(case):
    counting, closed, gaps = run(case)
    want = case["expect"]
    assert counting.bar is None, "a minute of the case was left forming"
    assert [told(bar, counting.row) for bar in closed] == want["bars"]
    assert [
        {"from": clock(g.from_ms), "to": clock(g.to_ms), "volume": g.volume, "why": g.why}
        for g in gaps
    ] == want["gaps"]
    found = {"since": clock(counting.since_ms), "before": counting.before,
             "after": counting.after, "vtt": counting.vtt}  # fmt: skip
    assert found == {key: want[key] for key in found}
    assert everywhere(counting, closed, gaps) == counting.vtt


def test_the_minutes_the_page_sums_are_written_as_the_service_sends_them():
    """vectors/sums.json is the page's half (frontend/src/sudarshan/flow/bars.test.ts): its first
    minutes are counted here from pictures and put in the wire's form, so the two halves meet."""
    sums = json.loads((Path(__file__).parent / "vectors" / "sums.json").read_text("utf-8"))
    assert sums["day"] == VECTORS["day"]
    case = {"session": ["09:15", "15:45"], "row": sums["row"], **sums["counted"]}
    _, closed, gaps = run(case)
    assert [[clock(line[0] * 1000)[:5], *line[1:]] for line in map(wire, closed)] == case["minutes"]
    assert gaps == []


def everywhere(counting: Count, closed: list[Bar], gaps: list[count.Gap]) -> int:
    forming = counting.bar.volume if counting.bar else 0
    return (counting.before + counting.after + forming + sum(bar.volume for bar in closed)
            + sum(gap.volume for gap in gaps))  # fmt: skip


@pytest.mark.parametrize("seed", range(12))
def test_every_contract_of_the_day_is_counted_once_whatever_happens(seed):
    """Trades, silences, cuts, restarts, late and stray pictures and the close, at random: the
    day's volume is always the sum of its places, and no minute is ever written twice."""
    dice = random.Random(seed)
    start, end = ms("09:15"), ms("09:40")
    counting = plain(start, end)
    closed: list[Bar] = []
    gaps: list[count.Gap] = []
    at, volume, price, traded = start - 5_000, 1_000, 2_400_000, start - 60_000
    while at < end + 60_000:
        at += dice.choice((120, 300, 450, 900, 4_000, 7_000))
        what = dice.random()
        if what < 0.05:
            counting.cut("feed")
        elif what < 0.08 and counting.mark():
            kept, row, bar, done = counting.mark(), counting.row, counting.bar, counting.done
            counting = plain(start, end)
            counting.resume(kept, row, bar, done, "restart")
        if what > 0.3:
            volume += dice.choice((65, 130, 650))
            traded = at - dice.choice((20, 100, 900))
            price += dice.choice((-90, -10, 0, 0, 10, 90))
        told_volume = volume - (500 if dice.random() < 0.03 else 0)  # a stray lower one
        spread = dice.choice(((-10, 10), (0, 50), (-50, 0), (-10_000_000, 0), (5, -5)))
        taken = counting.take({
            "ts_recv": at, "ltp": price / 100, "ltt": traded, "vtt": told_volume,
            "ltq": dice.choice((65, 0)), "bid": max(0, price + spread[0]) / 100,
            "ask": max(0, price + spread[1]) / 100,
        })  # fmt: skip
        closed += taken.closed
        gaps += [taken.gap] if taken.gap else []
        due = counting.close_due(at + dice.choice((0, 500, 5_000)))
        closed += [due] if due else []
        if counting.vtt is not None:
            assert everywhere(counting, closed, gaps) == counting.vtt
    minutes = [bar.minute for bar in closed]
    assert minutes == sorted(set(minutes)) and len(minutes) > 10
    assert all(start <= minute * MINUTE_MS < end for minute in minutes)
    assert all(gap.volume > 0 and gap.from_ms < gap.to_ms for gap in gaps)
    assert sum(bar.buy + bar.sell for bar in closed) > 0


def test_a_picture_that_says_nothing_of_the_volume_makes_none():
    counting = plain(ms("09:15"), ms("15:45"))
    base = {"ltp": 24000.0, "ltt": ms("09:15:01"), "bid": 1.0, "ask": 2.0}
    assert counting.take({**base, "ts_recv": ms("09:15:02")}) == count.NOTHING
    assert counting.take({**base, "ts_recv": None, "vtt": 9}) == count.NOTHING
    assert counting.vtt is None and counting.mark() is None
    counting.cut("feed")  # nothing was counted yet: nothing is lost
    assert counting.broken is None
    counting.take({**base, "ts_recv": ms("09:15:03"), "vtt": 65})
    counting.take({**base, "ts_recv": ms("09:15:04"), "vtt": float("nan")})
    counting.take({**base, "ts_recv": ms("09:15:05"), "vtt": True, "ltp": None})
    assert counting.vtt == counting.before == 65 and counting.bar is None


def test_the_volume_after_a_cut_waits_for_the_picture_that_tells_it():
    """A picture without the day's volume does not end the stretch: the gap runs to the one with."""
    counting = plain(ms("09:15"), ms("15:45"))
    base = {"ltp": 24000.0, "bid": 23999.0, "ask": 24000.0}
    counting.take({**base, "ltt": ms("10:00:00"), "ts_recv": ms("10:00:00"), "vtt": 1000})
    counting.cut("feed")
    counting.take({**base, "ltt": ms("10:01:00"), "ts_recv": ms("10:01:00")})
    taken = counting.take({**base, "ltt": ms("10:01:01"), "ts_recv": ms("10:01:01"), "vtt": 1650})
    assert taken.gap == count.Gap(ms("10:00:00"), ms("10:01:01"), 650, "feed")
    assert counting.bar.volume == 0


def test_a_minute_waits_three_seconds_for_its_last_trades():
    counting = plain(ms("09:15"), ms("15:45"))
    base = {"ltp": 24000.0, "bid": 23999.0, "ask": 24000.0}
    counting.take({**base, "ltt": ms("10:00:00"), "ts_recv": ms("10:00:00"), "vtt": 1000})
    counting.take({**base, "ltt": ms("10:00:01"), "ts_recv": ms("10:00:01"), "vtt": 1065})
    assert counting.close_due(ms("10:01:02.999")) is None
    assert counting.close_due(ms("10:01:03")).minute == ms("10:00") // MINUTE_MS
    assert counting.close_due(ms("10:05:00")) is None


@pytest.mark.parametrize("each", VECTORS["rows"], ids=lambda r: f"{r['kind']} at {r['price']}")
def test_how_tall_a_row_is(each):
    tick = round(each["tick"] * 100)
    row = row_for(round(each["price"] * 100), tick, each["kind"])
    assert row / 100 == each["row"]
    assert row % (tick or 5) == 0


def test_rows_join_into_wider_ones_with_nothing_cut_in_half():
    for price in range(2_399_000, 2_401_000, 10):
        for wide in (1_000, 2_500, 5_000):
            assert row_of(row_of(price, 500) * 500, wide) == row_of(price, wide)


def test_a_row_is_as_tall_as_the_first_judged_price_makes_it_and_stays():
    counting = Count(ms("09:15"), ms("15:45"), midnight_ms=MIDNIGHT,
                     row_at=lambda price: row_for(price, 5, "option"))  # fmt: skip
    base = {"bid": 1.0, "ltq": 65}
    counting.take({**base, "ltp": 400.0, "ask": 150.0, "ltt": MIDNIGHT - 1, "ts_recv": ms("10:00"),
                   "vtt": 5})  # fmt: skip
    assert counting.row is None, "yesterday's price says nothing of today's rows"
    counting.take({**base, "ltp": 150.0, "ask": 151.0, "ltt": ms("10:00:01"),
                   "ts_recv": ms("10:00:01"), "vtt": 65})  # fmt: skip
    assert counting.row == 50
    counting.take({**base, "ltp": 900.0, "ask": 901.0, "ltt": ms("10:00:02"),
                   "ts_recv": ms("10:00:02"), "vtt": 130})  # fmt: skip
    assert counting.row == 50 and sorted(counting.bar.cells) == [300, 1800]


def test_a_minutes_rows_as_bytes_and_back():
    cells = {4800: [130, 195], 4799: [195, 65], -1: [0, 2**40]}
    assert unpack(pack(cells)) == {-1: [0, 2**40], 4799: [195, 65], 4800: [130, 195]}
    assert list(unpack(pack(cells))) == [-1, 4799, 4800]
    assert unpack(pack({})) == {}
    for bad in (b"", b"\x02", pack(cells)[:-1]):
        with pytest.raises(ValueError):
            unpack(bad)


def test_what_is_a_price():
    assert paise(24000.45) == 2_400_045 and paise(1) == 100
    assert [paise(bad) for bad in (0, -1, None, True, "5", float("nan"), float("inf"), 0.001)] == [
        None] * 8  # fmt: skip


def test_the_vectors_day_is_a_day():
    assert clock(ms("09:15:00.200")) == "09:15:00.200"
    assert DAY + timedelta(days=1) > DAY
