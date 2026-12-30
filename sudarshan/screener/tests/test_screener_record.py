"""The day's closing record (M9.25, M9.9): its instants from the market clock on both sides of the
7 Dec 2026 change, the monthly rule, the IV and OI measurements, the record set claimed only in
its window and outside the screens' key limit, a restart that missed an instant, yesterday's OI
for a run, screener.db step 7 on a populated copy, and the record running while the screener is
off (SUDARSHAN_SCREENER_RECORD)."""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import time
from contextlib import closing
from datetime import date

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import FakeFeed, health
from test_screener_runs import NOW, SESSION, FakeSource, make_screen, run_once
from test_screener_runs import opened as opened  # noqa: F401  (the fixture)
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)
from test_screener_upgrade_migration import _dump, _run, _sql

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import config, migrations, record, record_ops
from sudarshan.screener import store as store_module
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.service import Service
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.universe import Listing

DAY = "2026-10-28"
NIFTY, BANK, VIX = "NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank", "NSE_INDEX|India VIX"
FUT = "NSE_FO|5"  # NIFTY30OCT26FUT


def _hm(day: str, at: int) -> str:
    return (
        f"{(at - ms(day, '00:00')) // 3_600_000:02d}:{(at - ms(day, '00:00')) // 60_000 % 60:02d}"
    )


# ---- the instants, from the market clock ---------------------------------------------------------
@pytest.mark.parametrize(
    ("day", "iv", "oi"),
    [("2026-12-04", "15:25", "15:45"), ("2026-12-07", "15:25", "15:50")],
)
def test_the_instants_follow_the_fo_close_of_the_day(day, iv, oi):
    """The F&O close is 15:40 to 6 Dec 2026 and 15:45 from Mon 7 Dec: the OI instant moves with
    it, read from the day's sessions, never from a fixed time."""
    found = record.instants(sessions_of(date.fromisoformat(day), trading_day=True))
    assert (_hm(day, found.iv_at), _hm(day, found.oi_at)) == (iv, oi)
    assert _hm(day, found.claim_from) == "15:10"
    assert found.claim_until == found.oi_at + 60_000


def test_a_special_session_takes_its_own_closes_and_a_holiday_none():
    muhurat = date(2026, 11, 8)  # 14:05-15:40 window: cash to 15:30, F&O to 15:40
    found = record.instants(
        sessions_of(muhurat, trading_day=True, window=(14 * 60 + 5, 15 * 60 + 40))
    )
    assert (_hm("2026-11-08", found.iv_at), _hm("2026-11-08", found.oi_at)) == ("15:25", "15:45")
    assert record.instants(sessions_of(date(2026, 12, 25), trading_day=False)) is None


def test_the_monthly_rule():
    weeklies = [date(2026, 12, 29), date(2027, 1, 5), date(2027, 1, 12), date(2027, 1, 26)]

    def away(today):
        def count(expiry):  # weekdays after today up to it, 25 Dec a holiday
            days, cur = 0, today
            while cur < expiry:
                cur = date.fromordinal(cur.toordinal() + 1)
                days += cur.weekday() < 5 and cur != date(2026, 12, 25)
            return days

        return count

    # 29 Dec 2026: the December contract expires that day, so January's is used
    assert record.monthly(weeklies, date(2026, 12, 29), away(date(2026, 12, 29))) == date(
        2027, 1, 26
    )
    # 24 Dec: 28 and 29 Dec are two sessions away (25 Dec is a holiday): December's
    assert record.monthly(weeklies, date(2026, 12, 24), away(date(2026, 12, 24))) == date(
        2026, 12, 29
    )
    # BANKNIFTY's monthly is its nearest expiry
    bank = [date(2026, 12, 29), date(2027, 1, 26)]
    assert record.monthly(bank, date(2026, 12, 1), away(date(2026, 12, 1))) == date(2026, 12, 29)


# ---- the measurements -------------------------------------------------------------------------------
def _listing(key, kind, strike, expiry):
    symbol = (
        f"NIFTY{expiry:%d%b%y}{strike}{kind}".upper()
        if kind != "FUT"
        else f"NIFTY{expiry:%d%b%y}FUT".upper()
    )
    return Listing(symbol, "NFO", key, kind, expiry=expiry, strike=strike * 100 if strike else None)


def test_measure_iv_a_normal_day_and_a_stale_leg():
    today, near, month = date(2026, 12, 1), date(2026, 12, 8), date(2026, 12, 29)
    at = ms("2026-12-01", "15:25")
    rows = []
    for expiry in (near, month):
        for strike in (25900, 26000, 26100):
            for kind in ("CE", "PE"):
                rows.append(_listing(f"{expiry:%d}{strike}{kind}", kind, strike, expiry))
    frames = {}
    for r in rows:
        iv = 0.10 if r.expiry == near else 0.14
        frames[r.key] = {"ltp": 100.0, "oi": 1000 if r.kind == "CE" else 1300, "iv": iv + (0.01 if r.kind == "PE" else 0),
                         "ts_recv": at - 30_000}  # fmt: skip
    away = lambda e: 5 if e == near else 20  # noqa: E731
    row = record.measure_iv("NIFTY", rows, frames, 2601000, at, today, away)
    assert row["atm_iv"] == repr((0.14 + 0.15) / 2) and row["near_iv"] == repr((0.10 + 0.11) / 2)
    assert row["straddle"] == 20000 and row["pcr"] == repr(1.3) and row["max_pain"] == 2600000
    assert (row["expiry"], row["near_expiry"], row["missed"]) == (20261229, 20261208, None)
    stale = dict(frames)
    stale["29" + "26000PE"] = {**frames["2926000PE"], "ts_recv": at - record.FRESH_MS - 1}
    row = record.measure_iv("NIFTY", rows, stale, 2601000, at, today, away)
    assert row["atm_iv"] is None and json.loads(row["missed"]) == {"atm_iv": "no_price"}
    nothing = record.measure_iv("BANKNIFTY", [], {}, None, at, today, away)
    assert nothing["atm_iv"] is None and json.loads(nothing["missed"]) == {"all": "no_listing"}


def test_measure_oi_leaves_out_todays_expiry_old_frames_and_no_oi():
    today = date(2026, 12, 1)
    inst = record.instants(sessions_of(today, trading_day=True))
    at = inst.oi_at - 10_000
    rows = [
        _listing("fut", "FUT", None, date(2026, 12, 29)),
        _listing("today", "CE", 26000, today),  # expires today: left out
        _listing("old", "PE", 26000, date(2026, 12, 8)),  # a frame of yesterday: left out
        _listing("zero", "CE", 26100, date(2026, 12, 8)),  # OI 0 is "not sent": left out
    ]
    frames = {
        "fut": {"oi": 5000, "ltp": 26050.5, "vtt": 900, "ts_recv": at},
        "today": {"oi": 10, "ltp": 1.0, "ts_recv": at},
        "old": {"oi": 20, "ltp": 1.0, "ts_recv": inst.fo_start - 1},
        "zero": {"oi": 0, "ltp": 1.0, "ts_recv": at},
    }
    assert record.measure_oi(rows, frames, inst, today) == [
        {"key": "fut", "oi": 5000, "close": 2605050, "volume": 900, "at": at}
    ]


# ---- the runtime: the window, the instants, a restart ----------------------------------------------
def _frames(at: int) -> list[tuple[str, dict]]:
    out = [(NIFTY, {"ltp": 25510.0}), (BANK, {"ltp": 57000.0}), (VIX, {"ltp": 12.5}),
           (FUT, {"ltp": 25550.0, "oi": 12_000, "vtt": 300})]  # fmt: skip
    for strike in range(25000, 26550, 50):
        out.append((f"NSE_FO|{1000 + strike}", {"ltp": 100.0, "oi": 1000, "iv": 0.12}))
        out.append((f"NSE_FO|{1000 + strike + 1}", {"ltp": 90.0, "oi": 1500, "iv": 0.13}))
    return [(k, {"key": k, "ltt": at, "ltq": 1, "ts_recv": at, **b}) for k, b in out]


def _feed(source, at: int) -> None:
    source.on_frame(HEALTH, health(at), at)
    for key, body in _frames(at):
        source.on_frame(key, json.dumps(body).encode(), at)


@pytest.fixture
def world(tmp_path, master_fixture):  # noqa: F811
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env(
        {"SUDARSHAN_SCREENER": "on", "SUDARSHAN_SCREENER_MAX_KEYS": "1"}
    )
    clock = {"now": ms(DAY, "09:14")}
    made = []

    def source():
        made.append(
            LiveSource(
                store, FakeFeed(), master_fixture, settings, lambda: clock["now"], Calendar()
            )
        )
        return made[-1]

    yield store, source, clock
    store.close()
    store_module.stop()


def _start(source, now: int) -> None:
    """What the feed job does on a new day: the day, then the record read on the store thread."""
    if source.new_day(now):
        asyncio.run(source.read_record())


def _step(source, now: int) -> None:
    """What the feed job does at a tick: the record's window, its instants, then the clock."""
    if source.record_moved(now) or source.window_due(now):
        source.refresh_universes([], now, reuse=True, outside=source.record_specs(now))
    asyncio.run(source.record_tick(now))
    source.on_clock(now)


def test_the_record_is_claimed_in_its_window_and_written_at_its_instants(world):
    store, make, clock = world
    source = make()
    _start(source, clock["now"])
    _step(source, ms(DAY, "15:09:59"))
    assert source.keys == frozenset(), "nothing is claimed before 15:10"
    _step(source, ms(DAY, "15:10"))
    assert {NIFTY, BANK, VIX} <= source.keys
    _feed(source, ms(DAY, "15:10:01"))
    _step(source, ms(DAY, "15:10:02"))
    record_keys = {m.key for m in source.members({"kind": "record", "underlying": "NIFTY"})}
    assert len(record_keys) == 43, "21 strikes a side each, and the future"
    assert record_keys <= source.keys, "past the screens' key limit of 1: the record is outside it"
    _feed(source, ms(DAY, "15:24:40"))
    _step(source, ms(DAY, "15:25:00") + 500)
    iv = store.read(OWNER, lambda tx: tx.daily("iv_daily", "NIFTY"))
    assert len(iv) == 1 and iv[0]["session"] == 20261028
    assert iv[0]["atm_iv"] == repr(0.125) and iv[0]["pcr"] == repr(1.5) and iv[0]["missed"] is None
    bank = store.read(OWNER, lambda tx: tx.daily("iv_daily", "BANKNIFTY"))
    assert json.loads(bank[0]["missed"]) == {"all": "no_listing"}, "no BANKNIFTY options: said"
    _feed(source, ms(DAY, "15:44:50"))
    _step(source, ms(DAY, "15:45:00") + 500)
    oi = store.read(OWNER, lambda tx: tx.oi_of_session(20261028))
    assert oi[FUT] == 12_000 and len(oi) == 43
    assert store.read(OWNER, lambda tx: tx.daily("iv_daily", "NIFTY"))[0]["vix"] == repr(12.5)
    _step(source, ms(DAY, "15:46:01"))
    assert source.keys == frozenset(), "let go a minute after the OI instant"
    asyncio.run(source.claim())
    assert source.feed.dropped == 1
    assert source.record_status()["missed"] == {}
    assert source.record_status()["left_out"] == {}, "everything fitted: nothing said"

    # the next day: yesterday's OI reaches a run, and the IV history its rank
    clock["now"] = ms("2026-10-29", "09:14")
    later = make()
    _start(later, clock["now"])
    assert later.prev_oi[FUT] == 12_000
    assert later.iv_history["NIFTY"] == (0.125,) and later.iv_before == {"NIFTY": 0.125}


def test_a_restart_at_1530_records_oi_and_says_iv_was_missed(world):
    store, make, clock = world
    clock["now"] = ms(DAY, "15:30")
    source = make()
    _start(source, clock["now"])
    _step(source, ms(DAY, "15:30"))
    assert source.record_status()["missed"] == {"iv": "not_running"}
    _feed(source, ms(DAY, "15:30:01"))
    _step(source, ms(DAY, "15:30:02"))
    _feed(source, ms(DAY, "15:44:50"))
    _step(source, ms(DAY, "15:45:00") + 500)
    assert store.read(OWNER, lambda tx: tx.daily("iv_daily", "NIFTY")) == [], "never filled later"
    assert store.read(OWNER, lambda tx: tx.oi_of_session(20261028))[FUT] == 12_000
    again = make()
    _start(again, ms(DAY, "16:00"))
    _step(again, ms(DAY, "16:00"))
    assert again.record_status()["missed"] == {"iv": "not_running"}
    assert again.record_status()["last_oi_session"] == 20261028


class _JobFeed(FakeFeed):
    """The fake feed as the feed job uses it: each receive moves the clock on and hands over what
    the feed would have delivered by then."""

    def __init__(self, clock: dict, script: list):
        super().__init__()
        self.clock, self.script = clock, list(script)

    async def receive(self):
        await asyncio.sleep(0.005)
        if not self.script:
            return []
        self.clock["now"], frames = self.script.pop(0)
        return frames

    def close(self) -> None:
        pass


def test_the_feed_job_awaits_the_records_read_and_writes_on_the_store_thread(
    world,
    monkeypatch,
    master_fixture,  # noqa: F811
):
    """v0.20.0 server review L1: the day-start read and the OI write ran on the screener's loop
    (``store.read`` and ``store.write`` wait for the store thread), so every op, run and alert
    waited for them: 218 to 310 ms for the OI write at full retention. Each is now awaited on the
    store thread. Here the store's part of each takes 0.6 s, and the loop must tick through it."""
    from types import SimpleNamespace

    from sudarshan.screener import runtime
    from sudarshan.screener.store import Tx
    from sudarshan.tasks import cancel_and_wait

    store, _make, clock = world
    held: dict[str, tuple[float, float]] = {}

    def slowed(name, real):
        def run(self, *args, **kwargs):
            start = time.perf_counter()
            time.sleep(0.6)
            held[name] = (start, time.perf_counter())
            return real(self, *args, **kwargs)

        return run

    monkeypatch.setattr(Tx, "oi_of_session", slowed("day-start read", Tx.oi_of_session))
    monkeypatch.setattr(Tx, "daily_put", slowed("OI write", Tx.daily_put))
    clock["now"], heard = ms(DAY, "15:44:40"), ms(DAY, "15:44:50")
    frames = [(HEALTH, health(heard))] + [(k, json.dumps(b).encode()) for k, b in _frames(heard)]
    feed = _JobFeed(clock, [(heard, frames), (ms(DAY, "15:45:00") + 500, [])])
    monkeypatch.setattr(runtime, "FeedLink", lambda *args: feed)
    monkeypatch.setattr(runtime.universe, "Master", lambda path: master_fixture)
    service = SimpleNamespace(
        store=store,
        settings=config.Settings.from_env({"SUDARSHAN_SCREENER_RECORD": "on"}),
        clock=lambda: clock["now"],
        ensure_calendar=Calendar,
        parts={},
        record_only=True,
    )

    async def main() -> list[float]:
        ticks: list[float] = []

        async def tick():
            while True:
                await asyncio.sleep(0.005)
                ticks.append(time.perf_counter())

        ticker = asyncio.create_task(tick())
        job = asyncio.create_task(runtime.run_feed(service, tick_s=0.05))
        try:
            for _ in range(800):
                await asyncio.sleep(0.01)
                source = service.parts.get("source")
                if source is not None and source.record_words.get("last_oi_session"):
                    break
        finally:
            await cancel_and_wait(job, ticker)
        return ticks

    ticks = asyncio.run(main())
    assert set(held) == {"day-start read", "OI write"}
    for name, (start, end) in held.items():
        points = [start, *(t for t in ticks if start < t < end), end]
        stall = max(b - a for a, b in zip(points, points[1:], strict=False))
        assert stall < 0.3, f"the loop stood still for {stall * 1000:.0f} ms during the {name}"
    assert store.read(OWNER, lambda tx: tx.daily("oi_daily", FUT))[0]["oi"] == 12_000


def test_day_record_answers_the_rows_and_waits_for_twenty_sessions():
    rows = [{"session": 20261028 + i, "atm_iv": repr(0.10 + i / 100), "near_iv": None, "straddle": 20000,
             "pcr": "1.5", "max_pain": 2550000, "vix": "12.5", "expiry": 20261124, "missed": None}
            for i in range(3)]  # fmt: skip
    got = record_ops.answer("NIFTY", rows)
    assert got["rows"][0]["straddle"] == 200.0 and got["rows"][0]["max_pain"] == 25500.0
    assert got["iv_rank"] is None
    assert (
        got["words"] == "IV rank and percentile wait for the IV history: 3 of 20 sessions recorded."
    )
    assert got["pcr_words"] == "PCR and max pain of the 21 strikes nearest the money"
    many = [
        {**rows[0], "session": 20260101 + i, "atm_iv": repr(0.10 + i / 1000)} for i in range(20)
    ]
    full = record_ops.answer("NIFTY", many)
    assert full["iv_rank"] == 100.0 and full["iv_percentile"] == 100.0
    assert record_ops.answer("NIFTY", [])["words"].startswith("Nothing is recorded yet")


# ---- screener.db step 7 ----------------------------------------------------------------------------
@pytest.fixture
def schema_six(opened, tmp_path):  # noqa: F811
    """A file an owner has used, forced back to schema 6: runs with entries (GA7), a pause, an
    iv_daily row in the old shape and the old oi_daily."""
    one = make_screen(opened)
    run_once(opened, one, FakeSource({"NSE_EQ|A": 12000, "NSE_EQ|B": 11000}), 4, NOW)
    opened.write(OWNER, lambda tx: tx.pause_open(SESSION, NOW - 60_000, "feed", end=NOW))
    path = opened.path
    opened.close()
    store_module.stop()
    copy = tmp_path / "copy" / "screener.db"
    copy.parent.mkdir()
    shutil.copy(path, copy)
    _sql(copy, "DROP TABLE iv_daily")
    _sql(copy, migrations.V1[[i for i, s in enumerate(migrations.V1) if "iv_daily" in s][0]])
    _sql(
        copy,
        "INSERT INTO iv_daily VALUES ('NIFTY', 20261027, '0.12', 20000, '1.1', 2550000, '12.0')",
    )
    _sql(copy, "ALTER TABLE oi_daily DROP COLUMN at")
    _sql(copy, "PRAGMA user_version = 6")
    return copy


def test_step_seven_on_a_populated_schema_six_file_keeps_every_row(schema_six):
    path = schema_six
    before = _dump(path)
    assert before["entry"], "GA7's entries are there"
    status = _run(path, "--status")
    assert status.returncode == 0 and "step 7 MISSING" in status.stdout, status.stdout
    assert _dump(path) == before and _sql(path, "PRAGMA user_version") == [(6,)]
    applied = _run(path)
    assert applied.returncode == 0 and "[OK] step 7" in applied.stdout, applied.stdout
    assert _sql(path, "PRAGMA user_version") == [(migrations.LATEST,)]
    after = _dump(path)
    assert after.pop("iv_daily") == [("NIFTY", 20261027, "0.12", 20000, "1.1", 2550000, "12.0",
                                      None, None, None, None, None, None)]  # fmt: skip
    before.pop("iv_daily")
    assert after == before, "a row of another table moved"
    columns = {r[1] for r in _sql(path, "PRAGMA table_info(oi_daily)")}
    assert "at" in columns
    nullable = {r[1]: r[3] for r in _sql(path, "PRAGMA table_info(iv_daily)")}
    assert nullable["atm_iv"] == 0, "a figure not measured is NULL, never a guess"
    # v0.20.0 server review L1: a session is looked up through its index, never a scan
    assert "oi_daily_session" in {r[1] for r in _sql(path, "PRAGMA index_list(oi_daily)")}
    plans = [_sql(path, f"EXPLAIN QUERY PLAN {query}")[-1][-1] for query in (
        "SELECT key, oi FROM oi_daily WHERE session = 20261027",
        "SELECT max(session) FROM oi_daily",
        "SELECT DISTINCT session FROM oi_daily ORDER BY session DESC LIMIT 1 OFFSET 119",
    )]  # fmt: skip
    assert all("oi_daily_session" in plan for plan in plans), plans
    again = _run(path)
    assert again.returncode == 0 and "up to date" in again.stdout


def test_step_seven_waits_while_the_service_holds_the_file(schema_six):
    before = _dump(schema_six)
    with closing(socket.socket()) as held:
        held.bind(("127.0.0.1", 0))
        held.listen(1)
        got = _run(schema_six, port=held.getsockname()[1])
    assert got.returncode == 0 and "sudarshan-screener is running" in got.stdout
    assert _dump(schema_six) == before


# ---- the record alone, the screener off (N3.4) ------------------------------------------------------
def _service(tmp_path, env: dict, jobs: dict, **extra) -> Service:
    with closing(socket.socket()) as free:
        free.bind(("127.0.0.1", 0))
        port = str(free.getsockname()[1])
    settings = config.Settings.from_env(
        {"SUDARSHAN_SCREENER_STATE_DIR": str(tmp_path), "SUDARSHAN_SCREENER_HTTP_PORT": port, **env}
    )
    return Service(settings, None, jobs=jobs, off_jobs={"claims": jobs["claims"]}, **extra)


def _health_once_running(service: Service, started: list) -> dict:
    async def go():
        task = asyncio.create_task(service.run())
        for _ in range(100):
            await asyncio.sleep(0.01)
            if started:
                break
        health = service.health()["screener_state"]
        service.stop()
        await task
        return health

    return asyncio.run(go())


@pytest.mark.parametrize(
    ("env", "store", "ran"),
    [
        ({"SUDARSHAN_SCREENER_RECORD": "on"}, "open", ["feed"]),
        ({}, "closed", ["claims"]),
    ],
)
def test_the_record_runs_alone_while_the_screener_is_off(tmp_path, env, store, ran):
    started: list[str] = []

    def job(name):
        async def run(service):
            started.append(name)
            await asyncio.sleep(3600)

        return run

    service = _service(tmp_path, env, {n: job(n) for n in ("feed", "runner", "outbox", "claims")})

    async def go():
        task = asyncio.create_task(service.run())
        for _ in range(100):
            await asyncio.sleep(0.01)
            if started:
                break
        health = service.health()["screener_state"]
        service.stop()
        await task
        return health

    health = asyncio.run(go())
    store_module.stop()
    assert started == ran and health["store"] == store
    assert health["record"] == ("on" if env else "off") and health["enabled"] is False
    assert service.record_only is bool(env)


@pytest.mark.parametrize(
    ("refusal", "sentence"),
    [
        (
            lambda: store_module.StoreError(store_module.WORDS["opened"], "disk I/O error"),
            store_module.WORDS["opened"],
        ),
        (lambda: migrations.SchemaTooNew(8, 7), migrations.SchemaTooNew.WORDS),
    ],
    ids=["file_refused", "newer_release"],
)
def test_a_record_that_cannot_open_its_file_says_why_in_health(tmp_path, refusal, sentence):
    """v0.20.0 server review L3: switched on with screener.db refusing to open, the record said
    only "off" in /health, as if the switch had not taken; the cause was in the journal alone."""
    started: list[str] = []

    def job(name):
        async def run(service):
            started.append(name)
            await asyncio.sleep(3600)

        return run

    def refuse(settings):
        raise refusal()

    jobs = {n: job(n) for n in ("feed", "runner", "outbox", "claims")}
    service = _service(tmp_path, {"SUDARSHAN_SCREENER_RECORD": "on"}, jobs, opener=refuse)
    health = _health_once_running(service, started)
    store_module.stop()
    assert (health["record"], health["store"], service.record_only) == ("off", "closed", False)
    assert health["reason"] == f"The day's closing record does not run. {sentence}"
    assert started == ["claims"], "the off-time claims job, as with both switches off"


def test_the_switch_is_read_and_ships_off():
    assert config.Settings.from_env({}).record is False
    assert config.Settings.from_env({"SUDARSHAN_SCREENER_RECORD": "on"}).record is True
    with pytest.raises(config.ConfigError):
        config.Settings.from_env({"SUDARSHAN_SCREENER_RECORD": "maybe"})


def test_the_record_keeps_120_sessions_of_oi_and_600_days_of_iv(opened):  # noqa: F811
    day_ms = 86_400_000
    sessions = [int(f"2026{m:02d}{d:02d}") for m in range(1, 12) for d in (1, 5, 9, 13, 17, 21, 25)]
    assert len(sessions) == 77

    def fill(tx):
        tx.daily_put("oi_daily", [{"key": "k", "session": s, "oi": 1} for s in sessions])
        tx.daily_put(
            "oi_daily", [{"key": "k", "session": 20251001 + i, "oi": 1} for i in range(50)]
        )
        tx.daily_put("iv_daily", [{"underlying": "NIFTY", "session": 20250101, "atm_iv": "0.1"},
                                  {"underlying": "NIFTY", "session": 20250601, "atm_iv": "0.1"}])  # fmt: skip

    opened.write(OWNER, fill)
    now = ms("2026-12-01", "16:00")
    counts = opened.write(OWNER, lambda tx: tx.record_prune(now))
    assert counts == {"oi_daily": 7, "iv_daily": 1}, (
        "127 sessions: the oldest 7 go; IV past 600 days"
    )
    left = opened.read(OWNER, lambda tx: tx.daily("oi_daily", "k", 400))
    assert len(left) == 120 and min(r["session"] for r in left) == 20251008
    assert [r["session"] for r in opened.read(OWNER, lambda tx: tx.daily("iv_daily", "NIFTY"))] == [
        20250601
    ]
    assert now - 600 * day_ms > ms("2025-01-01", "00:00")


def test_the_oi_and_iv_presets_wait_for_the_record_and_say_how_far_it_has_come():
    from sudarshan.screener import presets

    build_up = presets.preset("long_buildup")
    extremes = next(
        p for p in presets.PRESETS if p.waits and p.waits.startswith("Waits for the IV")
    )
    nothing = {"oi_sessions": 0, "iv_sessions": 0}
    assert presets.waits_now(build_up, nothing) == (
        "Waits for yesterday's open interest: the day's record keeps it from the next close."
    )
    assert presets.waits_now(build_up, {"oi_sessions": 1, "iv_sessions": 1}) is None
    assert presets.waits_now(extremes, {"oi_sessions": 7, "iv_sessions": 7}) == (
        "Waits for the IV history: 7 of 20 sessions recorded."
    )
    assert presets.waits_now(extremes, {"oi_sessions": 20, "iv_sessions": 20}) is None
    cards = {c["key"]: c for c in presets.library(recorded={"oi_sessions": 1, "iv_sessions": 3})}
    assert cards["long_buildup"]["usable"] is True and cards["long_buildup"]["reason"] is None
    assert cards[extremes.key]["usable"] is False
    assert cards[extremes.key]["reason"] == "Waits for the IV history: 3 of 20 sessions recorded."


def test_record_counts_reads_the_sessions_a_preset_waits_for(opened):  # noqa: F811
    def fill(tx):
        tx.daily_put("oi_daily", [{"key": "k", "session": 20261127, "oi": 1}])
        tx.daily_put("iv_daily", [
            {"underlying": "NIFTY", "session": 20261127, "atm_iv": "0.1"},
            {"underlying": "NIFTY", "session": 20261130, "atm_iv": "0.1"},
            {"underlying": "BANKNIFTY", "session": 20261127, "atm_iv": "0.2"},
            {"underlying": "BANKNIFTY", "session": 20261130, "atm_iv": None},
        ])  # fmt: skip

    opened.write(OWNER, fill)
    counts = opened.read(OWNER, lambda tx: tx.record_counts())
    assert counts == {"oi_sessions": 1, "iv_sessions": 1}, "a session without its ATM IV is not one"


def test_the_record_never_takes_the_claim_past_the_feed_quota(world, monkeypatch):
    from sudarshan.screener import runtime

    store, make, clock = world
    monkeypatch.setattr(runtime, "FEED_QUOTA", 10)
    source = make()
    _start(source, clock["now"])
    _step(source, ms(DAY, "15:10"))
    _feed(source, ms(DAY, "15:10:01"))
    _step(source, ms(DAY, "15:10:02"))
    assert len(source.keys) == 10, "a claim over the quota is refused whole by the feed"


def test_the_record_keys_the_quota_left_out_are_named_in_the_journal_and_health(
    world, monkeypatch, caplog
):
    """v0.20.0 server review L2: with the screens' limit raised and filled, the record's keys past
    the quota were left out in silence, and NIFTY's 15:25 and 15:50 rows stayed empty."""
    from sudarshan.screener import runtime

    store, make, clock = world
    monkeypatch.setattr(runtime, "FEED_QUOTA", 10)
    source = make()
    _start(source, clock["now"])
    _step(source, ms(DAY, "15:10"))
    _feed(source, ms(DAY, "15:10:01"))
    with caplog.at_level("INFO", logger="sudarshan.screener"):
        _step(source, ms(DAY, "15:10:02"))
        _step(source, ms(DAY, "15:10:03"))  # the same cut is said once
    record_keys = {m.key for m in source.members({"kind": "record", "underlying": "NIFTY"})}
    futures = {m.key for m in source.members({"kind": "record_futures"})}
    left_out = source.record_status()["left_out"]
    assert left_out == {
        "NIFTY strikes and future": len(record_keys - source.keys),
        "F&O futures": len(futures - source.keys),  # N6.1: RELIANCE's and SBIN's, placed last
    }
    assert left_out["NIFTY strikes and future"] > 0 and left_out["F&O futures"] == 2
    said = [r.getMessage() for r in caplog.records if "left out" in r.getMessage()]
    assert len(said) == 1 and "NIFTY strikes and future" in said[0], said
    assert "Lower SUDARSHAN_SCREENER_MAX_KEYS by at least" in said[0]
    _step(source, ms(DAY, "15:46:01"))
    assert source.record_status()["left_out"] == left_out, "kept for the day once the window shut"
