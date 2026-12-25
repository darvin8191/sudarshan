"""Reading the candles before now (M10.2 types 3 and 2b; market/warmup.py): what is due and when,
the waits after a failure, and the running service against a fake OpenAlgo /api/v1/history (never
an outside host): the 09:05 read, an alert set later, a pause in checking, and a history that
cannot be read."""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from alerts_fakes import FakeOpenAlgo, ist, wait_until
from candles_fakes import BEFORE, DAY, SHARE, alert, at, day_row, minute_rows, read, row
from market_fakes import FakeFeed, ms
from test_market_desk import closed, refused
from test_market_history import FakeHistory
from test_market_push import items
from test_market_push import started as pushed
from test_market_runtime import SBIN, Clock, create, record, started, stopped

from sudarshan.alerts.market import clock as market_clock
from sudarshan.alerts.market import history, past, runtime, sessions, warmup
from sudarshan.alerts.market.desk import OwnerDesk
from sudarshan.alerts.market.push import STATE_EVENT
from sudarshan.alerts.market.warmup import Warmup

EMA = {"what": "price_ema", "direction": "above", "length": 3}
KEY = SHARE["instrument_key"]
OTHER = SHARE | {"instrument_key": "NSE_EQ|INE002A01018", "symbol": "RELIANCE"}


def market(now: int, pauses=(), day: date = DAY) -> market_clock.Market:
    return market_clock.Market(
        sessions.day_key(day), sessions.sessions_of(day, trading_day=day.weekday() < 5),
        sessions.day_key(BEFORE), feed=market_clock.Feed("connected", True, now),
        pauses=tuple(pauses))  # fmt: skip


def due(held: past.Past, alerts, now: int, pauses=(), day: date = DAY):
    job = Warmup(None, held)
    return [(one.id, minutes, count) for one, minutes, count in
            job.due(alerts, market(now, pauses, day), now)]  # fmt: skip


# ---- what is due -----------------------------------------------------------------------------


def test_one_read_an_instrument_and_size_from_0905_for_the_most_any_alert_asks():
    alerts = [alert(EMA, id_=1), alert(EMA | {"length": 50}, id_=2),
              alert(EMA, id_=3, candle=5), alert(EMA, id_=4, instrument=OTHER),
              alert(EMA, id_=5, candle="day"),
              alert({"op": "crosses", "level": "100"}, kind="price", id_=6)]  # fmt: skip
    held = past.Past()
    assert due(held, alerts, at(9, 4, 59)) == []
    assert due(held, alerts, at(9, 5)) == [(3, 5, 15), (2, 15, 250), (4, 15, 15), (5, 0, 15)]
    held.give(KEY, 15, read(minute_rows(15, [100, 100]), minutes=15, count=15))
    assert (2, 15, 250) in due(held, alerts, at(9, 6))  # alert 2 needs more than was read
    held.give(KEY, 15, read(minute_rows(15, [100, 100]), minutes=15, count=250))
    assert due(held, alerts, at(9, 6)) == [(3, 5, 15), (4, 15, 15), (5, 0, 15)]


def test_nothing_is_read_on_a_closed_day_or_once_nothing_more_is_judged():
    alerts = [alert(EMA)]
    assert due(past.Past(), alerts, at(11, 0, day=date(2026, 12, 12)), day=date(2026, 12, 12)) == []
    assert due(past.Past(), alerts, at(15, 30, 4)) == [(1, 15, 15)]
    assert due(past.Past(), alerts, at(15, 30, 5)) == []


def test_the_first_minute_of_a_candle_and_a_pause_under_way_are_waited_out():
    alerts = [alert(EMA), alert(EMA, id_=2, candle="day")]
    held = past.Past()
    assert due(held, alerts, at(10, 0, 30)) == [(2, 0, 15)]  # the 09:45 candle has just ended
    assert due(held, alerts, at(10, 1)) == [(1, 15, 15), (2, 0, 15)]
    assert due(held, alerts, at(9, 15, 30)) == [(1, 15, 15), (2, 0, 15)]  # none ended today yet
    open_pause = market_clock.Pause(at(10, 5))
    assert due(held, alerts, at(10, 6), [open_pause]) == [(2, 0, 15)]


def test_a_pause_that_ended_makes_the_minutes_due_again_and_not_the_day():
    alerts = [alert(EMA), alert(EMA, id_=2, candle="day")]
    held = past.Past()
    held.give(KEY, 15, read(minute_rows(15, [100] * 12), minutes=15, count=15))
    held.give(KEY, 0, read(minute_rows(15, [100]), minutes=0, count=15))
    assert due(held, alerts, at(10, 6)) == []
    gap = market_clock.Pause(at(10, 1), at(10, 5))
    assert due(held, alerts, at(10, 6), [gap]) == [(1, 15, 15)]


def test_a_failed_read_waits_longer_each_time_and_a_new_day_starts_again():
    async def scenario():
        ticks, asked = [1000.0], []

        async def reader(one, minutes, count, now):
            asked.append(one.symbol)
            raise past.Unreadable("the last session's candles are not in the history yet")

        job = Warmup(reader, past.Past(), pace=history.Pace(0), monotonic=lambda: ticks[0])
        alerts, day = [alert(EMA)], [DAY]

        async def step():
            return await job.step(lambda: alerts, lambda: market(at(9, 5), day=day[0]),
                                  lambda: at(9, 5, day=day[0]))  # fmt: skip

        assert await step() == ([], [(KEY, "the last session's candles are not in the history yet")])
        for wait in (60, 120, 300):
            ticks[0] += wait - 1
            assert await step() == ([], [])
            ticks[0] += 1
            assert len((await step())[1]) == 1
        assert len(asked) == 4
        day[0] = date(2026, 12, 9)
        assert len((await step())[1]) == 1
        alerts.clear()  # its alert is gone: nothing of it is kept
        await step()
        assert job._failed == {}

    asyncio.run(scenario())


def test_a_round_ends_when_openalgo_does_not_answer_and_one_odd_reader_is_its_own():
    async def scenario():
        asked, down = [], [True]

        async def reader(one, minutes, count, now):
            asked.append(one.symbol)
            if down[0]:
                raise history.NoAnswer("OpenAlgo did not answer")
            if one.symbol == "TATAMOTORS":
                raise OverflowError("anything else")
            return read(minute_rows(15, [100] * 3), minutes=15, count=count)

        ticks = [1000.0]
        held = past.Past()
        job = Warmup(reader, held, pace=history.Pace(0), monotonic=lambda: ticks[0])
        alerts = [alert(EMA), alert(EMA, id_=2, instrument=OTHER)]
        now = at(9, 5)
        assert await job.step(lambda: alerts, lambda: market(now), lambda: now) == (
            [], [(KEY, "OpenAlgo did not answer")])  # fmt: skip
        assert asked == ["TATAMOTORS"]
        ticks[0] += 61
        down[0] = False
        assert await job.step(lambda: alerts, lambda: market(now), lambda: now) == (
            [OTHER["instrument_key"]], [(KEY, "its history could not be read")])  # fmt: skip
        assert held.read(OTHER["instrument_key"], 15).count == 15

    asyncio.run(scenario())


# ---- the running service ---------------------------------------------------------------------


class FakeCandles(FakeHistory):
    """Rows by (symbol, interval)."""

    def _answer(self, path: str, payload: dict) -> tuple[int, dict]:
        if path == history.PATH:
            self.data = {symbol: rows for (symbol, interval), rows in self.sizes.items()
                         if interval == payload.get("interval")}  # fmt: skip
        return super()._answer(path, payload)

    def __init__(self):
        super().__init__()
        self.sizes: dict[tuple[str, str], list] = {}


@pytest.fixture
def jumps(monkeypatch):
    """The test clock jumps minutes at a time: that is not the feed falling silent, so the
    runtime opens no pause for it (the gate still wants health as fresh as ever, and each test
    sends some at the new time before it trades)."""
    monkeypatch.setattr(runtime, "HEALTH_MAX_AGE_MS", 10**12)
    monkeypatch.setattr(runtime, "DAILY_CHECK_S", 0.05)


async def moved(rt, feed, clock, when) -> None:
    """The clock at ``when``, with the feed's health heard then."""
    clock.at = when
    await feed.send_health()
    await wait_until(lambda: rt._health.heard_at == ms(when))


def said(openalgo: FakeOpenAlgo) -> list[str]:
    lines = "\n".join(openalgo.messages).split("\n")
    return [line for line in lines if line.startswith("Alert: ")]


INDICATOR = {"kind": "indicator", "params": EMA}


def test_it_reads_at_0905_and_the_ticks_make_the_candles_from_there(alerts, quick, jumps):
    async def scenario():
        clock = Clock(ist(2026, 12, 8, 9, 4, 30))
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            openalgo.sizes[("SBIN", "15m")] = minute_rows(15, [100] * 12)
            settings = alerts(openalgo)
            create(settings, clock(), **INDICATOR)
            rt, task = await started(settings, feed, clock)
            assert feed.keys == {SBIN: "ltpc"}
            await asyncio.sleep(0.2)
            assert openalgo.calls == []  # 09:04:30: not yet
            clock.advance(31)
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)
            assert openalgo.calls[0][1] == {"symbol": "SBIN", "exchange": "NSE", "interval": "15m",
                                            "start_date": "2026-11-28",
                                            "end_date": "2026-12-07"}  # fmt: skip
            await moved(rt, feed, clock, ist(2026, 12, 8, 9, 29, 58))
            await feed.tick(SBIN, 101.0, cp=100.0)
            await wait_until(lambda: rt.stats["judged"] == 1)
            clock.advance(7)
            await wait_until(lambda: len(said(openalgo)) == 1)
            assert said(openalgo) == ["Alert: SBIN 15-min candle closed above EMA 3: close ₹101.00, "
                                      "EMA 3 ₹100.50 (09:15 to 09:30) (NSE)"]  # fmt: skip
            await stopped(rt, task)
            assert len(openalgo.calls) == 1  # never on a timer
            (event,) = record(settings, "events")
            assert (event["kind"], event["value"], event["level"], event["value_paise"],
                    event["level_paise"]) == ("indicator", "₹101.00", "₹100.50", 10100,
                                              10050)  # fmt: skip
            assert record(settings, "alert", 1)["status"] == "active"

    asyncio.run(scenario())


def test_an_alert_set_in_the_session_reads_todays_candles_too_and_a_pause_reads_again(
        alerts, quick, jumps):  # fmt: skip
    async def scenario():
        clock = Clock(ist(2026, 12, 8, 10, 20))
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            before = minute_rows(15, [100] * 12)
            today = [row(at(9, 15) + n * 900_000, close) for n, close in enumerate([99] * 5)]
            openalgo.sizes[("SBIN", "15m")] = before + today
            settings = alerts(openalgo)
            create(settings, clock(), **INDICATOR)
            rt, task = await started(settings, feed, clock)
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)
            assert openalgo.calls[0][1]["end_date"] == "2026-12-08"
            assert [bar.close for bar in rt.book.past.read(SBIN, 15).bars[-4:]] == [9900] * 4
            clock.advance(2)
            await feed.tick(SBIN, 99.0)
            await wait_until(lambda: rt.stats["judged"] == 1)
            feed.health |= {"state": "backoff", "subscriptions_live": False}
            await wait_until(lambda: rt._open is not None)
            clock.advance(30)
            await wait_until(lambda: rt._health.heard_at == ms(clock()))
            assert len(openalgo.calls) == 1
            openalgo.sizes[("SBIN", "15m")] = before + today[:-1] + [row(at(10, 15), 99.5)]
            feed.health |= {"state": "connected", "subscriptions_live": True}
            await wait_until(lambda: len(openalgo.calls) == 2)  # what the pause hid
            await wait_until(lambda: rt.book.past.read(SBIN, 15).forming == 9950)
            await stopped(rt, task)

    asyncio.run(scenario())


def test_with_the_history_unreadable_the_card_waits_and_nothing_fires(
        alerts, quick, jumps, monkeypatch):  # fmt: skip
    monkeypatch.setattr(warmup, "WAITS_S", (0.2,))

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 9, 20))
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            openalgo.status = 500
            settings = alerts(openalgo)
            create(settings, clock(), **INDICATOR)
            rt, task = await started(settings, feed, clock)
            desk = OwnerDesk(rt)
            assert desk.check(rt.alert(1), ms(clock())) == {
                "code": "waiting", "line": "Waiting for enough candles", "real_time": True}  # fmt: skip
            await moved(rt, feed, clock, ist(2026, 12, 8, 9, 29, 58))
            await feed.tick(SBIN, 140.0)
            await wait_until(lambda: rt.book.waiting(1) is not None)
            clock.advance(8)
            await asyncio.sleep(0.2)
            assert said(openalgo) == [] and len(openalgo.calls) >= 1
            openalgo.status = 200
            openalgo.sizes[("SBIN", "15m")] = minute_rows(15, [100] * 12) + [row(at(9, 15), 140)]
            await moved(rt, feed, clock, ist(2026, 12, 8, 9, 31, 1))
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)
            await wait_until(lambda: desk.check(rt.alert(1), ms(clock())) is None)
            await stopped(rt, task)
            assert said(openalgo) == []

    asyncio.run(scenario())


def test_the_page_sets_one_and_its_card_follows_the_read(alerts, quick, jumps, monkeypatch):
    """Through the desk, as the API calls it: refused in words, saved with its defaults, waiting
    while its candles are read, and pushed to the open apps the moment they are."""
    # The read is woken by the test, once the feed's health is heard at the new time: one that came
    # before it pushed the card as "the price feed is not answering".
    monkeypatch.setattr(runtime, "DAILY_CHECK_S", 60.0)

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 10, 0, 20))  # inside the minute that is waited out
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            today = [row(at(9, 15) + n * 900_000, 99) for n in range(4)]
            openalgo.sizes[("SBIN", "15m")] = minute_rows(15, [100] * 12) + today
            office, rt, task = await pushed(alerts(openalgo), feed, clock)
            share = {"symbol": "SBIN", "exchange": "NSE", "instrument_key": SBIN,
                     "tick_size": "0.05", "kind": "indicator"}  # fmt: skip
            bad = await refused(office.call("create", {"alert": share | {
                "params": EMA, "candle": 30}}))  # fmt: skip
            assert (bad.field, bad.message) == (
                "candle", "Pick a candle of 5, 15 or 60 minutes, or Day.")  # fmt: skip
            card = await office.call("create", {"alert": share | {"params": EMA}})
            assert card["words"] == {"condition": "Price crosses above EMA 3 on 15-min candles",
                                     "meta": "At 15-min candle close · ends 6 Feb 2027",
                                     "checks_at": None}  # fmt: skip
            assert (card["frequency"], card["candle_min"]) == ("at_close", 15)
            waiting = {"code": "waiting", "line": "Waiting for enough candles", "real_time": True}
            assert card["check"] == waiting
            await wait_until(lambda: not rt._daily_wake.is_set())  # the pass its save woke is over
            # 10:01:01: the 09:45 candle is whole in the history
            await moved(rt, feed, clock, ist(2026, 12, 8, 10, 1, 1))
            rt._daily_wake.set()
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)

            def told():
                briefs = [b for state in items(openalgo, STATE_EVENT) for b in state["alerts"]]
                return [b["check"] for b in briefs if b["id"] == card["id"]]

            await wait_until(lambda: told() and told()[-1] is None)
            state = await office.call("state", {})
            assert state["alerts"][0]["check"] is None
            await closed(rt, task)

    asyncio.run(scenario())


def test_the_previous_days_high_is_read_and_shown_and_its_break_is_told(alerts, quick, jumps):
    """Kind prev_day through the desk: set in the evening, its candle not there yet the next
    morning, then read; the card says today's level at once; the open above it is told."""

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 9, 6))
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            openalgo.sizes[("SBIN", "D")] = [day_row(date(2026, 12, 4), 799, 820, 790)]
            office, rt, task = await pushed(alerts(openalgo), feed, clock)
            card = await office.call("create", {"alert": {
                "symbol": "SBIN", "exchange": "NSE", "instrument_key": SBIN, "tick_size": "0.05",
                "kind": "prev_day", "params": {"what": "high"}}})  # fmt: skip
            assert card["words"] == {"condition": "Breaks the previous day's high",
                                     "meta": "Once a day · ends 6 Feb 2027", "checks_at": None}  # fmt: skip
            await wait_until(lambda: len(openalgo.calls) == 1)
            assert openalgo.calls[0][1] == {"symbol": "SBIN", "exchange": "NSE", "interval": "D",
                                            "start_date": "2026-11-28",
                                            "end_date": "2026-12-07"}  # fmt: skip
            clock.at = ist(2026, 12, 8, 9, 14)
            assert (await office.call("state", {}))["alerts"][0]["words"]["checks_at"] is None
            openalgo.sizes[("SBIN", "D")].append(day_row(BEFORE, 805, 812.4, 800))
            rt.warmup._failed.clear()  # its wait is over
            rt._daily_wake.set()

            def told():
                briefs = [b for state in items(openalgo, STATE_EVENT) for b in state["alerts"]]
                return [b.get("checks_at") for b in briefs if b["id"] == card["id"]]

            level = "Today's level: ₹812.40, yesterday's high"
            await wait_until(lambda: told() and told()[-1] == level)
            state = await office.call("state", {})
            assert state["alerts"][0]["words"]["checks_at"] == level
            await moved(rt, feed, clock, ist(2026, 12, 8, 9, 15, 1))
            await feed.tick(SBIN, 813.0, cp=805.0)
            await wait_until(lambda: len(said(openalgo)) == 1)
            assert said(openalgo) == ["Alert: SBIN opened above yesterday's high ₹812.40: "
                                      "first price ₹813.00 (NSE)"]  # fmt: skip
            await closed(rt, task)

    asyncio.run(scenario())


def test_a_restart_keeps_its_side_and_judges_the_candle_it_left(alerts, quick, jumps):
    """Stopped at 09:41 and back at 09:41:05 (no pause): the 09:30 candle is judged at its close
    against the side market.db kept, on candles read again."""

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 9, 20))
        async with FakeFeed(clock) as feed, FakeCandles() as openalgo:
            before = minute_rows(15, [100] * 12)
            openalgo.sizes[("SBIN", "15m")] = before + [row(at(9, 15), 99)]
            settings = alerts(openalgo)
            create(settings, clock(), **INDICATOR)
            rt, task = await started(settings, feed, clock)
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)
            for when, price in ((ist(2026, 12, 8, 9, 29, 58), 99.0),
                                (ist(2026, 12, 8, 9, 41, 0), 99.2)):  # fmt: skip
                await moved(rt, feed, clock, when)
                judged = rt.stats["judged"]
                await feed.tick(SBIN, price)
                await wait_until(lambda n=judged: rt.stats["judged"] == n + 1)
            assert rt.book.state(1).side == -1
            await stopped(rt, task)
            clock.advance(5)
            openalgo.sizes[("SBIN", "15m")] = before + [row(at(9, 15), 99), row(at(9, 30), 99.2)]
            rt, task = await started(settings, feed, clock)
            assert rt.book.state(1).side == -1
            await wait_until(lambda: rt.book.past.read(SBIN, 15) is not None)
            await moved(rt, feed, clock, ist(2026, 12, 8, 9, 44, 50))
            await feed.tick(SBIN, 101.0, ltq=9)
            await wait_until(lambda: rt.stats["judged"] == 1)
            clock.advance(16)
            await wait_until(lambda: len(said(openalgo)) == 1)
            # 100 -> 99.5 (09:15) -> 100.25 (09:30)
            assert "EMA 3 ₹100.25 (09:30 to 09:45)" in said(openalgo)[0]
            await stopped(rt, task)

    asyncio.run(scenario())
