"""The earlier sessions' daily volumes (M10.2 type 4, the day's volume against its average):
read from a fake OpenAlgo /api/v1/history, never an outside host. The pacing (one call a
second), a failure, the cache per instrument and session, and the 09:05 start."""

from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta

import httpx
import pytest
from alerts_fakes import API_KEY, OWNER, FakeOpenAlgo, ist, wait_until
from market_fakes import FakeFeed, ms
from test_market_runtime import Clock, create, market_of, record, stopped

from sudarshan.alerts.market import history, runtime, sessions, spec
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.runtime import MarketRuntime
from sudarshan.alerts.outbox import Pacer
from sudarshan.alerts.owner import Owner
from sudarshan.autologin.schedule import IST

TODAY = date(2026, 12, 8)
SBIN = "NSE_EQ|INE062A01020"
RELIANCE = "NSE_EQ|INE002A01018"
DAY_WAY = {"kind": "volume", "params": {"way": "day", "times": "1.5"}}


def stamp(day: date) -> int:
    """A daily candle's timestamp as OpenAlgo sends it: the day's start in IST, epoch seconds."""
    return int(datetime(day.year, day.month, day.day, tzinfo=IST).timestamp())


def rows(count: int, volume: int = 3_100_000, last: date = TODAY - timedelta(days=1)) -> list:
    return [{"timestamp": stamp(last - timedelta(days=n)), "open": 1, "high": 1, "low": 1,
             "close": 1, "volume": volume} for n in reversed(range(count))]  # fmt: skip


class FakeHistory(FakeOpenAlgo):
    """OpenAlgo with /api/v1/history: ``data`` per symbol, each call recorded with its time."""

    def __init__(self):
        super().__init__()
        self.data: dict[str, list] = {}
        self.calls: list[tuple[float, dict]] = []
        self.status = 200

    def _answer(self, path: str, payload: dict) -> tuple[int, dict]:
        if path != history.PATH:
            return super()._answer(path, payload)
        self.calls.append((time.monotonic(), {k: v for k, v in payload.items() if k != "apikey"}))
        if payload.get("apikey") != self.key:
            return self.BAD_KEY
        if self.status != 200:
            return self.status, {"status": "error", "message": "broker error"}
        return 200, {"status": "success", "data": self.data.get(payload["symbol"], [])}


def alert(key: str, symbol: str, id_: int, params=None) -> spec.Alert:
    fields = {"instrument_key": key, "symbol": symbol, "exchange": "NSE", "tick_size": "0.05",
              "kind": "volume", "params": params or {"way": "day"}}  # fmt: skip
    row = spec.check(fields, ms(ist(2026, 12, 8, 9, 0)))
    return spec.Alert.of(row | {"id": id_, "version": 1, "status": "active"})


# ---- the rows ---------------------------------------------------------------------------------


def test_only_complete_sessions_count_oldest_first():
    data = rows(3, 100) + [{"timestamp": stamp(TODAY) + 3600, "volume": 999_999}]
    data[0]["volume"] = 70
    assert history.volumes(list(reversed(data)), TODAY) == (70, 100, 100)  # today's row left out


@pytest.mark.parametrize("data", [None, {"rows": []}, [{"volume": 5}], [{"timestamp": 1.5e9}],
                                  [{"timestamp": 1.5e9, "volume": -1}], ["x"],
                                  [{"timestamp": True, "volume": 5}]])  # fmt: skip
def test_rows_that_cannot_be_read_are_refused(data):
    with pytest.raises(history.Unreadable):
        history.volumes(data, TODAY)


@pytest.mark.parametrize("row", [{"timestamp": 1.8e12, "volume": 5},  # milliseconds, not seconds
                                 {"timestamp": float("inf"), "volume": 5},
                                 {"timestamp": -1e18, "volume": 5},
                                 {"timestamp": 1.5e9, "volume": float("inf")}])  # fmt: skip
def test_a_row_that_cannot_be_converted_is_unreadable_never_another_error(row):
    """Review M1: an OverflowError here ended the daily job and with it every market alert."""
    with pytest.raises(history.Unreadable):
        history.volumes(rows(3) + [row], TODAY)


def test_a_reader_that_raises_anything_else_fails_that_one_instrument_only():
    async def scenario():
        book = Book()

        async def reader(one, today):
            if one.symbol == "SBIN":
                raise OverflowError("timestamp out of range for platform time_t")
            return (5, 6, 7)

        daily = history.Daily(reader, book.daily, book.set_daily, pace=history.Pace(0))
        alerts, session = [alert(SBIN, "SBIN", 1), alert(RELIANCE, "RELIANCE", 2)], 20261208
        done, failed = await daily.step(alerts, TODAY, session, ist(2026, 12, 8, 9, 5))
        assert done == [RELIANCE] and failed == [(SBIN, "its history could not be read")]
        assert await daily.step(alerts, TODAY, session, ist(2026, 12, 8, 9, 6)) == ([], [])

    asyncio.run(scenario())


def test_an_answer_with_no_earlier_session_is_a_failed_read():
    """Review L1: an empty success was kept all session as "fewer than 5 sessions"."""
    for data in ([], rows(1, 55, TODAY)):
        with pytest.raises(history.Unreadable, match="no earlier session"):
            history.volumes(data, TODAY)


def test_a_round_ends_at_the_first_no_answer_and_the_maps_are_pruned():
    """Review L2: with OpenAlgo down every due instrument waited its 20 s in turn."""

    async def scenario():
        clock, asked, book = [1000.0], [], Book()

        async def reader(one, today):
            asked.append(one.symbol)
            raise history.NoAnswer("OpenAlgo did not answer")

        daily = history.Daily(reader, book.daily, book.set_daily, pace=history.Pace(0),
                              monotonic=lambda: clock[0])  # fmt: skip
        alerts = [alert(SBIN, "SBIN", 1), alert(RELIANCE, "RELIANCE", 2)]
        now = ist(2026, 12, 8, 9, 5)
        assert await daily.step(alerts, TODAY, 20261208, now) == (
            [], [(SBIN, "OpenAlgo did not answer")])  # fmt: skip
        assert asked == ["SBIN"]  # RELIANCE was not asked
        assert await daily.step(alerts, TODAY, 20261208, now) == ([], [])  # all wait 5 minutes
        clock[0] += 301
        await daily.step(alerts, TODAY, 20261208, now)
        assert asked == ["SBIN", "SBIN"] and set(daily._failed) == {SBIN, RELIANCE}
        await daily.step(alerts[:1], TODAY, 20261208, now)  # RELIANCE's alert is gone
        assert set(daily._failed) == {SBIN}
        await daily.step([], TODAY, 20261209, now)  # a new session
        assert daily._failed == {}

    asyncio.run(scenario())


def test_the_book_drops_an_earlier_sessions_volumes():
    """Kept for the session even when the alert is edited (an edit must not read again)."""
    book = Book()
    book.set_daily(SBIN, 20261207, [1, 2])
    book.set_daily(RELIANCE, 20261208, [3])
    assert set(book._daily) == {RELIANCE}


# ---- the pace and what is due -----------------------------------------------------------------


def test_the_pace_is_one_call_a_second():
    now, slept = [100.0], []

    async def sleep(seconds: float) -> None:
        slept.append(round(seconds, 3))
        now[0] += seconds

    async def scenario():
        pace = history.Pace(monotonic=lambda: now[0], sleep=sleep)
        await pace.wait()  # the first goes at once
        now[0] += 0.25  # the call took a quarter of a second
        await pace.wait()
        await pace.wait()
        now[0] += 5  # a long call: the next goes at once
        await pace.wait()

    asyncio.run(scenario())
    assert slept == [0.75, 1.0]


def test_what_is_due_one_per_instrument_from_0905_and_never_twice_a_session():
    book = Book()
    daily = history.Daily(None, book.daily, book.set_daily)
    session = sessions.day_key(TODAY)
    alerts = [alert(SBIN, "SBIN", 1), alert(SBIN, "SBIN", 2, {"way": "day", "days": 10}),
              alert("NSE_EQ|INE002A01018", "RELIANCE", 3),
              alert("NSE_EQ|INE467B01029", "TCS", 4, {"way": "window"})]  # fmt: skip
    assert daily.due(alerts, session, ist(2026, 12, 8, 9, 4, 59)) == []
    assert [a.id for a in daily.due(alerts, session, ist(2026, 12, 8, 9, 5))] == [1, 3]
    book.set_daily(SBIN, session, [1, 2, 3])
    assert [a.id for a in daily.due(alerts, session, ist(2026, 12, 8, 11, 0))] == [3]
    assert [a.id for a in daily.due(alerts, session + 1, ist(2026, 12, 9, 9, 5))] == [1, 3]


# ---- against the fake /api/v1/history ---------------------------------------------------------


def test_three_instruments_are_read_a_second_apart_then_never_again_that_session():
    async def scenario():
        async with FakeHistory() as openalgo, httpx.AsyncClient(trust_env=False) as client:
            names = {SBIN: "SBIN", "NSE_EQ|INE002A01018": "RELIANCE", "NSE_EQ|INE467B01029": "TCS"}
            for symbol in names.values():
                openalgo.data[symbol] = rows(25) + rows(1, 55, TODAY)  # with today's own row
            book = Book()

            async def reader(one, today):
                return await history.read(client, openalgo.url, API_KEY, one.symbol,
                                          one.exchange, today)  # fmt: skip

            daily = history.Daily(reader, book.daily, book.set_daily)
            alerts = [alert(key, symbol, n) for n, (key, symbol) in enumerate(names.items(), 1)]
            session, now = sessions.day_key(TODAY), ist(2026, 12, 8, 9, 5)
            done, failed = await daily.step(alerts, TODAY, session, now)
            assert sorted(done) == sorted(names) and failed == []
            starts = [at for at, _ in openalgo.calls]
            assert len(starts) == 3
            assert all(b - a >= 0.99 for a, b in zip(starts, starts[1:], strict=False))
            assert openalgo.calls[0][1] == {"symbol": "SBIN", "exchange": "NSE", "interval": "D",
                                            "start_date": "2026-07-21",
                                            "end_date": "2026-12-07"}  # fmt: skip
            assert book._daily[SBIN] == (session, (3_100_000,) * 25)  # today's row is not in it
            # the cache: nothing is due, and another alert on a read instrument asks nothing
            more = [*alerts, alert(SBIN, "SBIN", 9, {"way": "day", "days": 10})]
            assert await daily.step(more, TODAY, session, now) == ([], [])
            assert len(openalgo.calls) == 3 and daily.calls == 3

    asyncio.run(scenario())


def test_a_failed_read_leaves_the_alert_waiting_and_is_tried_again_after_five_minutes():
    async def scenario():
        clock = [1000.0]
        async with FakeHistory() as openalgo, httpx.AsyncClient(trust_env=False) as client:
            openalgo.status = 500
            book = Book()

            async def reader(one, today):
                return await history.read(client, openalgo.url, API_KEY, one.symbol,
                                          one.exchange, today)  # fmt: skip

            daily = history.Daily(reader, book.daily, book.set_daily, monotonic=lambda: clock[0])
            alerts, session = [alert(SBIN, "SBIN", 1)], sessions.day_key(TODAY)
            now = ist(2026, 12, 8, 9, 5)
            done, failed = await daily.step(alerts, TODAY, session, now)
            assert done == [] and failed == [(SBIN, "OpenAlgo answered without the history")]
            assert not book.daily(SBIN, session)
            clock[0] += 299
            assert await daily.step(alerts, TODAY, session, now) == ([], [])  # not asked again yet
            assert len(openalgo.calls) == 1
            clock[0] += 2
            openalgo.status, openalgo.data["SBIN"] = 200, rows(20)
            assert (await daily.step(alerts, TODAY, session, now))[0] == [SBIN]
            assert book.daily(SBIN, session) and len(openalgo.calls) == 2

    asyncio.run(scenario())


def test_a_wrong_key_an_answer_that_is_not_json_and_no_listener_are_unreadable():
    async def scenario():
        async with FakeHistory() as openalgo, httpx.AsyncClient(trust_env=False) as client:
            with pytest.raises(history.Unreadable):
                await history.read(client, openalgo.url, "not-the-key", "SBIN", "NSE", TODAY)
            url = openalgo.url
        async with httpx.AsyncClient(trust_env=False) as client:
            with pytest.raises(history.Unreadable, match="the API key is not sent"):
                await history.read(client, url, API_KEY, "SBIN", "NSE", TODAY)

    asyncio.run(scenario())


# ---- in the running service -------------------------------------------------------------------


async def started(settings, feed, clock) -> tuple[MarketRuntime, asyncio.Task]:
    rt = MarketRuntime(settings, market_of(feed), owner_reader=lambda: Owner(OWNER, API_KEY),
                       pacer=Pacer(), clock=clock)  # fmt: skip
    task = asyncio.create_task(rt.run())
    await wait_until(lambda: rt.state == "running")
    while rt._health is None:
        await feed.send_health()
        await asyncio.sleep(0.02)
    await wait_until(lambda: SBIN in feed.keys)
    await asyncio.sleep(0.15)
    return rt, task


def spikes(openalgo) -> list[str]:
    """The volume spike lines Telegram got (a restart's pause has its own line)."""
    lines = "\n".join(openalgo.messages).split("\n")
    return [line for line in lines if "volume spike" in line]


def test_the_service_reads_at_0905_and_the_alert_fires_once_on_the_days_volume(
        alerts, quick, monkeypatch):  # fmt: skip
    monkeypatch.setattr(runtime, "DAILY_CHECK_S", 0.05)

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 9, 4, 30))
        async with FakeFeed(clock) as feed, FakeHistory() as openalgo:
            openalgo.data["SBIN"] = rows(20)
            settings = alerts(openalgo)
            create(settings, clock(), **DAY_WAY)
            rt, task = await started(settings, feed, clock)
            assert feed.keys == {SBIN: "full"}
            await asyncio.sleep(0.3)
            assert openalgo.calls == []  # 09:04:30: not yet
            clock.advance(31)
            await wait_until(lambda: rt.book.daily(SBIN, 20261208))
            assert len(openalgo.calls) == 1
            await stopped(rt, task)
            # a service that starts again reads again: nothing of it is kept on disk
            clock.at = ist(2026, 12, 8, 10, 0)
            rt, task = await started(settings, feed, clock)
            await wait_until(lambda: rt.book.daily(SBIN, 20261208))
            assert len(openalgo.calls) == 2
            clock.advance(1)
            await feed.tick(SBIN, 800.0, vtt=4_000_000)
            await wait_until(lambda: rt.stats["judged"] == 1)
            clock.advance(1)
            await feed.tick(SBIN, 801.0, vtt=4_650_000, ltq=2)
            await wait_until(lambda: len(spikes(openalgo)) == 1)
            assert spikes(openalgo) == [
                "Alert: SBIN volume spike: day's volume 46,50,000, 1.5 times the 20-day average "
                "31,00,000 (NSE)"
            ]
            clock.advance(1)
            await feed.tick(SBIN, 802.0, vtt=9_000_000, ltq=3)
            await asyncio.sleep(0.3)
            await stopped(rt, task)
            assert len(spikes(openalgo)) == 1  # once a day
            assert len(openalgo.calls) == 2  # and no read beyond the restart's own
            assert record(settings, "alert", 1)["status"] == "active"

    asyncio.run(scenario())


def test_with_the_history_unreadable_the_card_waits_and_nothing_fires(alerts, quick, monkeypatch):
    monkeypatch.setattr(runtime, "DAILY_CHECK_S", 0.05)

    async def scenario():
        clock = Clock(ist(2026, 12, 8, 10, 0))
        async with FakeFeed(clock) as feed, FakeHistory() as openalgo:
            openalgo.status = 500
            settings = alerts(openalgo)
            create(settings, clock(), **DAY_WAY)
            rt, task = await started(settings, feed, clock)
            await wait_until(lambda: len(openalgo.calls) == 1)
            clock.advance(1)
            await feed.tick(SBIN, 800.0, vtt=99_000_000)
            await wait_until(lambda: rt.book.waiting(1) is not None)
            from sudarshan.alerts.market import words

            assert (
                words.note_words(rt.book.waiting_reason(1, 0)) == "Waiting for the 20-day average"
            )
            await asyncio.sleep(0.3)
            await stopped(rt, task)
            assert openalgo.bodies == [] and len(openalgo.calls) == 1  # no fire, no hammering

    asyncio.run(scenario())
