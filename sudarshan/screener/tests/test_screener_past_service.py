"""Past days inside the service (M9.1 D4): the job, /health and the presets on and off; the whole
way through the feed's real request governor to a fake Upstox on this machine; the replay check
on past days. No other host is reached."""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

import httpx
import past_fakes as pf
import pytest
from past_fakes import NIFTY, FakeFeed, FakeMaster, ms
from test_screener_check import _day_ticks
from test_screener_past_reader import Run
from test_screener_runs import SPEC
from test_screener_runtime import Calendar
from test_screener_service import FERNET, settings_for, until

from sudarshan.feed.config import Settings as FeedSettings
from sudarshan.feed.service import FeedService
from sudarshan.screener import check, screen_ops, spec, words
from sudarshan.screener import presets as P
from sudarshan.screener import store as store_module
from sudarshan.screener.history import governor, m15, m15_rows, reader, replay, rows
from sudarshan.screener.history.days import Day
from sudarshan.screener.ops import REGISTRY
from sudarshan.screener.runs import Member
from sudarshan.screener.service import JOBS, Service
from sudarshan.screener.store import OWNER, ScreenerStore

sys.path.append(str(Path(__file__).resolve().parents[2] / "feed" / "tests"))
import feed_fakes as ff  # noqa: E402


def service_at(tmp_path, feed_url: str, jobs, **env) -> Service:
    (tmp_path / "state").mkdir(exist_ok=True)
    settings = settings_for(
        ff.free_port(), SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path / "state"),
        SUDARSHAN_SCREENER_FEED_URL=feed_url, SUDARSHAN_NSE_HOLIDAYS_FILE=str(tmp_path / "holidays.txt"),
        SUDARSHAN_NSE_EXTRA_DAYS_FILE=str(tmp_path / "extra.txt"), **env,
    )  # fmt: skip
    made = Service(settings, FERNET, jobs=jobs)
    made.clock = lambda: ms(2026, 12, 22, 16, 10)
    return made


async def served(service, scenario):
    task = asyncio.create_task(service.run())
    try:
        await until(lambda: service.state in ("running", "off"))
        async with httpx.AsyncClient(trust_env=False) as http:
            url = f"http://127.0.0.1:{service.settings.http_port}/health"
            await scenario(lambda: http.get(url))
    finally:
        service.stop("test")
        await asyncio.wait_for(task, 20)


async def past_of(ask) -> dict:
    return (await ask()).json()["screener_state"]["parts"].get("past")


# ---- the job in the service -------------------------------------------------------------------
def test_the_service_runs_it_and_says_so_in_health(tmp_path, monkeypatch):
    calendar = pf.calendar_at(tmp_path)
    monkeypatch.setattr(reader, "PACE_S", 0.01)
    monkeypatch.setattr(reader.universe, "Master", lambda path: FakeMaster())

    async def scenario():
        async with FakeFeed(calendar) as feed:
            service = service_at(tmp_path, feed.url, {"past": JOBS["past"]},
                                 DATABASE_URL="sqlite:////nonexistent/openalgo.db")  # fmt: skip

            async def ready(ask):
                for _ in range(400):
                    found = await past_of(ask)
                    if found and found.get("candles_15", {}).get("sessions") == 90:
                        break
                    await asyncio.sleep(0.02)
                assert found == {
                    "switch": "on", "up_to": 20261222, "wanted": 6, "ready": 6, "waiting": 0,
                    "failed": 0, "none": 0, "to_read": 0, "left_out": 0, "in_trouble": [],
                    "requests": 6,
                    "candles_15": {"wanted": 5, "ready": 5, "sessions": 90, "in_trouble": [],
                                   "requests": 25},
                    "option_chains": {"sessions": 0, "last": None, "to_keep": 0, "failed": 0},
                }  # fmt: skip
                assert (reader.past_sessions(service), reader.sessions_15(service)) == (620, 90)
                said = (await REGISTRY["state"](service, {}))["past"]
                assert (said["on"], said["sessions_15"]) == (True, 90)
                assert said["words"] == words.rests_words(True, 90, 90)
                cards = {c["key"]: c for c in (await REGISTRY["presets"](service, {}))["presets"]}
                assert cards["two_day_reversal"]["usable"], cards["two_day_reversal"]["reason"]
                assert cards["volume_spike"]["reason"] == P.WAITS_LIST
                assert cards["ema_cross_15"]["usable"] and cards["supertrend_turn"]["usable"]

            await served(service, ready)
            assert "past" in service.parts and service.parts["past"].governor._client.is_closed

    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_as_shipped_the_service_asks_only_for_the_switch(tmp_path):
    calendar = pf.calendar_at(tmp_path)

    async def scenario():
        async with FakeFeed(calendar, on=False) as feed:
            service = service_at(tmp_path, feed.url, {"past": JOBS["past"]})

            async def off(ask):
                await until(lambda: feed.polls >= 1)
                await asyncio.sleep(0.05)
                assert await past_of(ask) == {"switch": "off"}
                assert feed.asked == feed.asked_15 == []
                assert reader.past_sessions(service) is reader.sessions_15(service) is None
                assert "past_sessions" not in await screen_ops.recorded(service)
                assert (await REGISTRY["state"](service, {}))["past"] == {
                    "on": False, "sessions_15": 0, "words": words.rests_words(False, 0, 90),
                }  # fmt: skip
                cards = {c["key"]: c for c in (await REGISTRY["presets"](service, {}))["presets"]}
                assert cards["two_day_reversal"]["reason"] == P.WAITS_THREE_DAYS

            await served(service, off)

    asyncio.run(asyncio.wait_for(scenario(), 60))


def test_the_days_record_alone_reads_no_past_days(tmp_path):
    """SUDARSHAN_SCREENER off with the record on runs the feed job only (service.py)."""
    pf.calendar_at(tmp_path)
    service = service_at(tmp_path, "http://127.0.0.1:1", {"past": JOBS["past"]},
                         SUDARSHAN_SCREENER="off", SUDARSHAN_SCREENER_RECORD="on")  # fmt: skip

    async def scenario():
        async def nothing(ask):
            assert await past_of(ask) is None and "past" not in service.parts

        await served(service, nothing)

    asyncio.run(asyncio.wait_for(scenario(), 30))


def test_a_step_that_fails_is_logged_and_the_job_goes_on(monkeypatch, caplog):
    steps = []

    class Failing:
        async def step(self):
            steps.append(1)
            if len(steps) == 1:
                raise store_module.StoreError("the disk is full")
            if len(steps) == 2:
                raise RuntimeError("a bug")
            await asyncio.Event().wait()

    waits = []

    async def sleep(seconds):
        waits.append(seconds)

    monkeypatch.setattr(reader, "_made", lambda service: Failing())
    monkeypatch.setattr(reader.asyncio, "sleep", sleep)

    class Fake:
        store, parts = object(), {}

    async def scenario():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(reader.run_past(Fake()), 0.2)

    asyncio.run(scenario())
    assert waits == [300.0, 60.0] and len(steps) == 3
    assert "trying again in five minutes" in caplog.text


# ---- through the real governor ----------------------------------------------------------------
@pytest.fixture
def feed_env(tmp_path):
    def make(fake, **overrides) -> dict[str, str]:
        (tmp_path / "token").write_text(ff.TOKEN + "\n")
        (tmp_path / "keys.txt").write_text("ltpc NSE_INDEX|Nifty 50\n")
        clients = tmp_path / "clients"
        clients.mkdir(exist_ok=True)
        (clients / governor.CLIENT).write_text("s" * 43 + "\n")
        return {
            "SUDARSHAN_UPSTOX_TOKEN_FILE": str(tmp_path / "token"),
            "SUDARSHAN_FEED_KEYS": str(tmp_path / "keys.txt"),
            "SUDARSHAN_FEED_STATE_DIR": str(tmp_path / "feed-state"),
            "SUDARSHAN_NSE_HOLIDAYS_FILE": str(tmp_path / "holidays.txt"),
            "SUDARSHAN_NSE_EXTRA_DAYS_FILE": str(tmp_path / "extra.txt"),
            "SUDARSHAN_UPSTOX_API_BASE": fake.api_base,
            "SUDARSHAN_FEED_HTTP_PORT": "0", "SUDARSHAN_FEED_ZMQ_PORT": "0",
            "SUDARSHAN_FEED_ALWAYS_ON": "1", "SUDARSHAN_FEED_CLIENTS_DIR": str(clients),
            "SUDARSHAN_DEPLOYED_TAG_FILE": str(tmp_path / "deployed_tag"),
            "SUDARSHAN_FEED_REST": "on", **overrides,
        }  # fmt: skip

    return make


@pytest.fixture
def store(tmp_path):
    made = ScreenerStore(tmp_path / "screener.db")
    yield made
    made.close()
    store_module.stop()


class Url:
    """What Run needs of a feed: where it is and whether its switch is on."""

    listens = True

    def __init__(self, service, on: bool):
        self.url, self.on = f"http://127.0.0.1:{service.http_port}", on


@pytest.mark.parametrize(
    ("clock", "switch", "token", "ready", "calls"),
    [
        (ms(2026, 12, 22, 16, 10), "on", ff.TOKEN, 6, 31),  # and 25 for the 15-minute candles
        (ms(2026, 12, 22, 14, 0), "on", ff.TOKEN, 0, 0),  # the feed's own clock says market hours
        (ms(2026, 12, 22, 16, 10), "off", ff.TOKEN, 0, 0),
        (ms(2026, 12, 22, 16, 10), "on", "another-token", 0, 1),
    ],
    ids=["evening", "market-hours", "switched-off", "token-refused"],
)
def test_through_the_feeds_own_governor(
    tmp_path, store, feed_env, monkeypatch, clock, switch, token, ready, calls
):
    """The real governor in front of a fake Upstox: its allow-list takes the path as the reader
    writes it, its key check lets the screener in, and each of its refusals rests the pass."""
    calendar = pf.calendar_at(tmp_path)
    monkeypatch.setenv("SUDARSHAN_FEED_CLIENTS_DIR", str(tmp_path / "clients"))
    history = FakeFeed(calendar)

    async def candles(path: str):
        parts = path.split("/")
        read = history.whole if parts[4:6] == ["days", "1"] else history.whole_15
        reply = read(unquote(parts[3]), date.fromisoformat(parts[7]),
                     date.fromisoformat(parts[6]))  # fmt: skip
        return 200, reply.body, {}

    async def scenario():
        async with ff.FakeUpstox(token=token) as fake:
            fake.rest_answer = candles
            env = feed_env(fake, SUDARSHAN_FEED_REST=switch)
            feed = FeedService(FeedSettings.from_env(env), clock=lambda: clock / 1000)
            task = asyncio.create_task(feed.run())
            try:
                await ff.wait_until(lambda: feed._client is not None)
                at = ms(2026, 12, 22, 16, 10)
                async with Run(store, Url(feed, True), calendar, at=at) as run:
                    assert await governor.Governor.switched_on(run.reader.governor) is (
                        switch == "on"
                    )
                    await run.until(at + 40_000)
                    status = run.reader.status()
                    assert (status["ready"], status["failed"]) == (ready, 0)
                    assert len(fake.rest_calls) == calls
                    if ready:
                        path, auth = fake.rest_calls[0]
                        assert path == ("/v3/historical-candle/NSE_INDEX%7CNifty%2050/days/1/"
                                        "2026-12-22/2024-06-05")  # fmt: skip
                        assert auth == f"Bearer {ff.TOKEN}", "the feed's token, never the reader's"
                        counted = feed.rest.health()["apis"]["historical-candle"]["clients"]
                        # the test's clock runs without waiting, so some wait for their second
                        counts = counted.pop(governor.CLIENT)
                        assert not counted and (counts["calls"], counts["refusals"]) == (31, 0)
                        assert len(run.reader.book.sessions(NIFTY)) == 620
                        assert fake.rest_calls[6][0] == (
                            "/v3/historical-candle/NSE_INDEX%7CNifty%2050/minutes/15/"
                            "2026-12-22/2026-11-25"
                        )
                        assert run.reader.book.usable_m15(NIFTY) == 90
            finally:
                feed.stop("test")
                await asyncio.wait_for(task, 10)

    asyncio.run(asyncio.wait_for(scenario(), 60))


# ---- the replay check -------------------------------------------------------------------------
A, B = "NSE_EQ|INE000A01010", "NSE_EQ|INE001A01018"


def test_the_replay_judges_day_conditions_on_the_same_days(tmp_path, monkeypatch):
    """Close above its 3-day average and above last week's high, on the 28th of October: A trades at
    101 after a month at 90, a match; B at 80, a miss."""
    monkeypatch.setattr("test_screener_check.A", A)
    monkeypatch.setattr("test_screener_check.B", B)
    sessions = pf.sessions(pf.calendar_at(tmp_path), 20261001, 20261027)
    made = ScreenerStore(tmp_path / "screener.db")

    def fill(tx):
        for key in (A, B):
            rows.replace(tx, key, [Day(s, 9_000, 9_000, 9_000, 9_000, 10) for s in sessions])
            rows.put(tx, rows.Read(key, key, rows.OK, complete_to=20261028))
        rows.replace(tx, "NSE_EQ|C", [Day(20261027, 1, 1, 1, 1, 1)])
        rows.put(tx, rows.Read("NSE_EQ|C", "C", rows.OK, complete_to=20261028))
        tx.meta_set(reader.SWITCH, "on", 1)

    made.write(OWNER, fill)
    engine = check.open_read_only(tmp_path / "screener.db")
    try:
        past = replay.book_from(engine, [A, B], 20261028)
        assert sorted(past.reads()) == [A, B] and past.on
        assert past.sessions(A)[-1] == 20261027, "no day of the replayed one, nor after it"
        made.write(OWNER, lambda tx: tx.meta_set(reader.SWITCH, "off", 1))
        assert replay.book_from(engine, [A, B], 20261028) is None
    finally:
        engine.dispose()
        made.close()
        store_module.stop()

    lines = [
        {"id": "c1", "on": True, "left": {"field": "close", "tf": 15}, "op": "gt",
         "right": {"ind": "sma", "p": {"length": 3}, "tf": "D", "at": {"ago": 1}}},
        {"id": "c2", "on": True, "left": {"field": "close", "tf": 15}, "op": "gt",
         "right": {"field": "prev_week_high"}},
    ]  # fmt: skip
    stored = {**SPEC, "name": "Days", "target": None, "where": {"all": lines}}
    stored.pop("rank")
    screens = [{"id": 1, "version": 1, "name": "Days", "spec": spec.check(stored),
                "status": "active", "updated_at": ms(2026, 10, 28, 9)}]  # fmt: skip
    members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
    (first,) = asyncio.run(check.replay_day(
        _day_ticks("09:31:05"), screens, {"fno_stocks": members}, Calendar(), stored={"past": past},
    ))  # fmt: skip
    assert (first.matched, first.entered, first.not_checked) == (1, ("AAA",), 0), first


def test_the_replay_judges_a_long_line_on_the_same_15_minute_candles(tmp_path, monkeypatch):
    """Close above the average of 30 candles of 15 minutes at the day's first check: A trades at 101
    after two days at 90, a match; B at 80, a miss. Without the candles neither can be judged."""
    monkeypatch.setattr("test_screener_check.A", A)
    monkeypatch.setattr("test_screener_check.B", B)
    sessions = pf.sessions(pf.calendar_at(tmp_path), 20261001, 20261027)
    made = ScreenerStore(tmp_path / "screener.db")
    flat = m15.pack([m15.Quarter(k, 9_000, 9_000, 9_000, 9_000, 1) for k in range(25)])

    def fill(tx):
        for key in (A, B):
            rows.replace(tx, key, [Day(s, 9_000, 9_000, 9_000, 9_000, 25) for s in sessions])
            rows.put(tx, rows.Read(key, key, rows.OK, complete_to=20261028))
            m15_rows.keep(tx, key, dict.fromkeys(sessions[-2:], flat), 0)
            m15_rows.put(tx, m15_rows.Read15(key, key))
        tx.meta_set(reader.SWITCH, "on", 1)

    made.write(OWNER, fill)
    engine = check.open_read_only(tmp_path / "screener.db")
    try:
        with_15 = replay.book_from(engine, [A, B], 20261028)
        made.write(OWNER, lambda tx: tx.conn.exec_driver_sql("DROP TABLE m15_day"))
        without = replay.book_from(engine, [A, B], 20261028)
    finally:
        engine.dispose()
        made.close()
        store_module.stop()
    line = {"id": "c1", "on": True, "left": {"field": "close", "tf": 15}, "op": "gt",
            "right": {"ind": "sma", "p": {"length": 30}, "tf": 15}}  # fmt: skip
    stored = {**SPEC, "name": "Average", "target": None, "where": {"all": [line]}}
    stored.pop("rank")
    screens = [{"id": 1, "version": 1, "name": "Average", "spec": spec.check(stored),
                "status": "active", "updated_at": ms(2026, 10, 28, 9)}]  # fmt: skip
    members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
    counts = []
    for past in (with_15, without):
        (first,) = asyncio.run(check.replay_day(
            _day_ticks("09:31:05"), screens, {"fno_stocks": members}, Calendar(),
            stored={"past": past},
        ))  # fmt: skip
        counts.append((first.matched, first.entered, first.not_checked))
    assert counts == [(1, ("AAA",), 0), (0, (), 2)]


# ---- what a line rests on, said where it is built ----------------------------------------------
@pytest.mark.parametrize(
    ("on", "sessions", "quarter", "other"),
    [
        (False, 0, "Past days are switched off on the server, so each morning this line starts from "
         "that day's own candles.", "Candles of this size start afresh each morning."),
        (True, 0, "The 15-minute candles of earlier days are not read yet; they are read after the "
         "close and before 08:30. Until then this line starts from the day's own candles.", None),
        (True, 1, "For shares and indices it goes on from the 15-minute candles of earlier days: 1 "
         "session is read so far, of the 90 kept. The rest is read after the close and before "
         "08:30.", None),
        (True, 90, "For shares and indices it goes on from the 15-minute candles of the last 90 "
         "sessions, so it is ready at the day's first candle. A share first followed during the day "
         "starts from that day's own candles.",
         "Candles of this size start afresh each morning: earlier days are kept in candles of 15 "
         "minutes. For a line that is ready at the day's first candle, pick 15, 30 or 60 minutes."),
    ],
)  # fmt: skip
def test_the_builder_says_what_minute_candles_rest_on(on, sessions, quarter, other):
    said = words.rests_words(on, sessions, 90)
    assert said["quarter"] == quarter
    assert other is None or said["other"] == other
