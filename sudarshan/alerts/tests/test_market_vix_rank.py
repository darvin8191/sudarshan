"""India VIX's rank and percentile in its own last year (M10.2, D9, kind vix_rank): the figures held to
the IV tab's own cases, the level and an alert through a day (vectors/vix_rank.json), a restart, a
pause, a candle's close, what is refused, the words, and the year read from OpenAlgo's history.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path

import pytest
from alerts_fakes import ist, wait_until
from candles_fakes import BEFORE, DAY, INDEX, Day, alert, at, day_row, read, weekdays_before
from market_fakes import FakeFeed
from test_market_desk import closed, heard, opened
from test_market_runtime import Clock
from test_market_warmup import FakeCandles, jumps, moved  # noqa: F401 (jumps is a fixture)

from sudarshan.alerts.market import clock, engine, spec, words
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import vix_rank

HERE = Path(__file__).parent
VECTORS = json.loads((HERE / "vectors" / "vix_rank.json").read_text("utf-8"))
TAB = json.loads((HERE.parents[2] / "frontend/src/sudarshan/options/volContext.vectors.json")
                 .read_text("utf-8"))  # fmt: skip
KEY = "NSE_INDEX|India VIX"
VIX = {"instrument_key": KEY, "symbol": "INDIAVIX", "exchange": "NSE_INDEX"}
ABOVE = {"what": "rank", "direction": "above", "level": 80}
YEAR = [[20, 126], [10, 126]]


def ids(name):
    return [case["name"] for case in VECTORS[name]]


def closes(runs) -> list[float]:
    return [close for close, sessions in runs for _ in range(sessions)]


def year(runs):
    return vix_rank.year_of([round(close * 100) for close in closes(runs)])


# ---- the figures -----------------------------------------------------------------------------------


@pytest.mark.parametrize("case", TAB["year"], ids=[case["name"] for case in TAB["year"]])
def test_the_figures_are_the_iv_tabs(case):
    want, value = case["expect"], round(case["value"] * 100)
    found = year(case["runs"])  # the read leaves today and later out before it comes here
    if want["kind"] == "few":
        assert found == Waiting(vix_rank.FEW, want["sessions"])
        return
    assert (len(found.closes), found.low / 100, found.high / 100) == (
        want["sessions"], want["low"], want["high"])  # fmt: skip
    assert vix_rank.place("rank", found, value) == want["rank"]
    assert vix_rank.place("percentile", found, value) == want["percentile"]


@pytest.mark.parametrize("case", VECTORS["level"], ids=ids("level"))
def test_a_level_is_a_range_of_india_vix(case):
    found = year(case["runs"])
    got = vix_rank.level_of(case["what"], found, case["level"])
    if case["want"] is None:
        assert got is None
        return
    assert [got[0] / 100, got[1] / 100] == case["want"]
    placed = {value: vix_rank.place(case["what"], found, value) for value in range(1, 4100)}
    up, down = got
    assert placed[up] >= case["level"] > placed[up - 1]
    assert placed[down] <= case["level"] < placed[down + 1]


# ---- an alert through a day ------------------------------------------------------------------------


def moment(text: str) -> int:
    hours, minutes = text.split(":")
    return at(int(hours), int(minutes))


def rows(runs) -> list[dict]:
    values = closes(runs)
    return [day_row(day, close, volume=0)
            for day, close in zip(weekdays_before(DAY, len(values)), values, strict=True)]  # fmt: skip


def day_of(one: spec.Alert, runs, **more) -> Day:
    day = Day(one)
    asked = weekdays_before(DAY, 400)[0]
    day.give(
        KEY, 0, read(rows(runs), minutes=0, count=252, segment="NSE_INDEX", asked=asked, **more)
    )
    return day


def vix_alert(params=ABOVE, **fields) -> spec.Alert:
    return alert(params, "vix_rank", VIX, **fields)


@pytest.mark.parametrize("case", VECTORS["day"], ids=ids("day"))
def test_an_alert_through_a_day(case):
    params = {"what": case.get("what", "rank"), "level": case["level"],
              "direction": case["direction"]}  # fmt: skip
    set_at = moment(case["set"]) if "set" in case else 0
    day = day_of(vix_alert(params, frequency="every_time", set_at=set_at), case["runs"])
    for time, value in case["values"]:
        day.trade(value, moment(time), KEY)
    got = [[f"{words._hm(f.trade_time)}", "above" if f.direction > 0 else "below", f.figure[0],
            f.figure[4] == vix_rank.OPENED] for f in day.fires]  # fmt: skip
    assert got == case["want"]
    reason = day.book.waiting_reason(1, 0)
    assert (None if reason is None else words.note_words(reason)) == case.get("waits")


def test_until_the_year_is_read_it_waits_and_nothing_fires():
    day = Day(vix_alert())
    assert day.trade(30, at(9, 15), KEY)[0].note.code == vix_rank.UNREAD
    assert words.note_words(day.book.waiting_reason(1, 0)) == (
        "Waiting for India VIX's daily closes of the last year")  # fmt: skip
    # read at 09:40: what stood at yesterday's close is known, so what it crossed since is told
    asked = weekdays_before(DAY, 400)[0]
    day.give(KEY, 0, read(rows(YEAR), minutes=0, count=252, segment="NSE_INDEX", now=at(9, 40),
                          asked=asked))  # fmt: skip
    day.trade(18.73, at(9, 41), KEY)
    [fire] = day.fires
    assert words.describe(day.alerts[1], fire, DAY) == (
        "INDIAVIX rank crossed above 80",
        "now 87 at 18.73 · of its last 252 sessions (10.00 to 20.00) · first checked at 09:40",
    )


def test_a_restart_goes_on_from_its_side_and_tells_what_its_pause_hid():
    one = vix_alert()
    day = day_of(one, YEAR)
    day.trade(17, at(10, 0), KEY)
    kept = day.book.state(1)._replace(derived=None, forming=None)  # what market.db keeps
    again = day_of(one, YEAR, now=at(10, 6))
    again.book.put(one, engine.State(*kept[:9]))
    again.pauses = (clock.Pause(at(10, 1), at(10, 5), "service"),)
    again.trade(18.2, at(10, 7), KEY)
    [fire] = again.fires
    assert fire.found_later == (at(10, 1), at(10, 5)) and fire.figure[4] is None
    assert words.line(one, fire, DAY).endswith(
        "(index) (seen after a pause in market alerts, 10:01 to 10:05)")  # fmt: skip


def test_at_a_candles_close_it_says_that_candles_own_figure():
    day = day_of(vix_alert(frequency="at_close", candle=15), YEAR)
    day.trade(17, at(9, 20), KEY)
    day.trade(18.73, at(9, 40), KEY)
    day.trade(15, at(9, 46), KEY)  # the next candle's first value, which closes the last one
    [fire] = day.fires
    assert words.describe(day.alerts[1], fire, DAY) == (
        "INDIAVIX 15-min candle closed with its rank above 80",
        "87, close 18.73 (09:30 to 09:45) · of its last 252 sessions (10.00 to 20.00)",
    )
    assert words.amounts(day.alerts[1], fire) == ("87", "80")


def test_the_card_says_what_india_vix_stands_at_the_level_today():
    for direction, where in (("above", "17.95 or more"), ("below", "18.04 or less"),
                             ("either", "17.95 to 18.04")):  # fmt: skip
        one = vix_alert(ABOVE | {"direction": direction})
        day = day_of(one, YEAR)
        assert day.book.today_words(one, day.market(at(9, 10)), DAY) == (
            f"Rank 80 today: {where} · of its last 252 sessions (10.00 to 20.00)")  # fmt: skip
    assert words.condition(one) == "Rank in its last year crosses 80"
    assert Day(one).book.today_words(one, day.market(at(9, 10)), DAY) is None


@pytest.mark.parametrize(("change", "field"), [
    ({"level": 0}, "level"), ({"level": 100}, "level"), ({"level": "50.5"}, "level"),
    ({"level": None}, "level"), ({"direction": "up"}, "direction"), ({"what": "iv"}, "what"),
])  # fmt: skip
def test_what_cannot_be_asked_is_refused(change, field):
    with pytest.raises(spec.SpecError) as refused:
        vix_alert(ABOVE | change)
    assert refused.value.field == field


def test_it_is_india_vixs_only():
    with pytest.raises(spec.SpecError) as refused:
        alert(ABOVE, "vix_rank", INDEX)
    assert (refused.value.field, str(refused.value)) == (
        "instrument", VECTORS["refusals"]["instrument"])  # fmt: skip


@pytest.mark.parametrize(("typed", "stored"), VECTORS["typed"])
def test_a_typed_level_is_a_whole_number_or_refused(typed, stored):
    if stored is not None:
        assert vix_alert(ABOVE | {"level": typed}).params["level"] == stored
        return
    with pytest.raises(spec.SpecError) as refused:
        vix_alert(ABOVE | {"level": typed})
    assert (refused.value.field, str(refused.value)) == ("level", VECTORS["refusals"]["level"])


# ---- through the desk ------------------------------------------------------------------------------


def test_the_year_is_read_from_the_history_and_an_open_past_the_level_is_told(
    alerts,
    quick,
    jumps,  # noqa: F811
):
    async def scenario():
        now = Clock(ist(2026, 12, 8, 9, 6))
        async with FakeFeed(now) as feed, FakeCandles() as openalgo:
            openalgo.sizes[("INDIAVIX", "D")] = rows(YEAR)
            office, rt, task = await opened(alerts(openalgo), feed, now)
            made = await office.call("create", {"alert": VIX | {
                "tick_size": None, "kind": "vix_rank", "params": ABOVE}})  # fmt: skip
            assert made["words"]["condition"] == "Rank in its last year crosses above 80"
            await wait_until(lambda: len(openalgo.calls) == 1)
            asked = openalgo.calls[0][1]
            assert (asked["symbol"], asked["interval"], asked["end_date"]) == (
                "INDIAVIX", "D", "2026-12-07")  # fmt: skip
            days = (BEFORE - date.fromisoformat(asked["start_date"])).days
            assert days > 365  # 252 sessions and room for holidays
            await wait_until(lambda: rt.book.past.read(KEY, 0) is not None)
            state = await office.call("state", {})
            assert state["alerts"][0]["words"]["checks_at"].startswith(
                "Rank 80 today: 17.95 or more"
            )
            await moved(rt, feed, now, ist(2026, 12, 8, 9, 15, 1))
            await heard(rt, feed, KEY)
            await feed.tick(KEY, 18.6)
            await wait_until(lambda: openalgo.messages)
            assert ("Alert: INDIAVIX rank opened above 80: first 86 at 18.60 · of its last 252 sessions "
                    "(10.00 to 20.00) (index)") in openalgo.messages[0]  # fmt: skip
            await closed(rt, task)

    asyncio.run(scenario())
