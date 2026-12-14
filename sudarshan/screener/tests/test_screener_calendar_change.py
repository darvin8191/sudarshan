"""The calendar files changed while the screener runs (switch-on rehearsal S2, v0.24.0).

The price gate (the live source's Market) took today's sessions from the calendar once, at the
day's start, and so did the run loop. A holiday taken out of the file (or an extra trading day
written in) while the screener ran then changed nothing: no trade was counted, the line said
"Market closed" and no screen was checked until a restart, while market alerts, which ask the
calendar every 30 s, followed at once. Both now ask again every 30 s, and the feed job reads the
record's instants again when the sessions moved. A real TradingCalendar on files the test
rewrites; the real LiveSource, run loop, feed job and store; the feed is a fake.
"""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

from screener_helpers import ms
from test_screener_feed_runtime import FakeFeed, frame, health
from test_screener_runs import SPEC
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.autologin.schedule import TradingCalendar
from sudarshan.screener import config, runner, runtime, spec
from sudarshan.screener import store as store_module
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.tasks import cancel_and_wait

DAY = "2026-10-28"  # a Wednesday
RELIANCE = "NSE_EQ|INE002A01018"


def calendar_files(tmp_path, holidays: str) -> TradingCalendar:
    (tmp_path / "holidays.txt").write_text(holidays, encoding="utf-8")
    return TradingCalendar(tmp_path / "holidays.txt", tmp_path / "extra.txt")


def rewrite(path, text: str, at_s: int) -> None:
    """The owner's edit: new text, and a modification time the calendar has not seen."""
    path.write_text(text, encoding="utf-8")
    os.utime(path, (at_s, at_s))


def test_a_holiday_taken_out_of_the_file_opens_the_gate_and_the_checks(tmp_path, master_fixture):  # noqa: F811
    calendar = calendar_files(tmp_path, f"{DAY}  # listed by mistake\n")
    store = ScreenerStore(tmp_path / "screener.db")
    clock = {"now": ms(DAY, "08:50")}
    try:
        settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
        source = LiveSource(store, FakeFeed(), master_fixture, settings, lambda: clock["now"],
                            calendar)  # fmt: skip
        source.new_day(clock["now"])
        assert source.market.sessions == {}, "a holiday, as the file says at the start"
        stored = spec.check({**SPEC, "target": None})
        store.write(OWNER, lambda tx: tx.screen_insert(stored["name"], stored, "active",
                                                       ms(DAY, "08:55")))  # fmt: skip
        source.refresh_universes([stored["universe"]], ms(DAY, "08:55"))
        asyncio.run(source.claim())
        made = runner.Runner(store, source, lambda: clock["now"], calendar)
        assert (
            asyncio.run(made.tick(ms(DAY, "08:56"))) == 0 and made.sessions(ms(DAY, "08:56")) == {}
        )

        # 09:05: the line comes out of the file; the next asks (within 30 s) see a trading day
        rewrite(tmp_path / "holidays.txt", "# none this month\n", 1_800_000_000)
        assert source.follow_calendar(ms(DAY, "09:05")) is True
        assert "NSE_EQ" in source.market.sessions and source.market.today == 20261028
        assert source.follow_calendar(ms(DAY, "09:05:40")) is False, "nothing moved since"
        assert "NSE_EQ" in made.sessions(ms(DAY, "09:05:30"))

        # the gate counts the trades, the line is not "Market closed", and the 09:30 check runs
        vtt = 0
        for step in range(0, 15 * 60 + 6, 5):  # health every 5 s from 09:15, a trade a minute
            at = ms(DAY, "09:15:00") + step * 1000
            clock["now"] = at
            sealed = source.on_frame(HEALTH, health(at), at)
            if step % 60 == 5 and step < 15 * 60:
                vtt += 10
                sealed += source.on_frame(RELIANCE, frame(RELIANCE, at, 101 + step // 60, vtt), at)
            source.persist(sealed + source.on_clock(at))
        assert source.counts["trades"] == 15
        assert source.engine_facts(clock["now"])["trading"] is True
        assert asyncio.run(made.tick(clock["now"])) == 1
        (run,) = store.read(OWNER, lambda tx: tx.runs_session(20261028))
        assert run["candle_end"] == ms(DAY, "09:30") and run["matched"] == 1, run
    finally:
        store.close()
        store_module.stop()


class _QuietFeed(FakeFeed):
    """The feed link the job builds: health once a tick, no trade."""

    def __init__(self, clock):
        super().__init__()
        self.clock = clock

    async def receive(self):
        await asyncio.sleep(0.02)
        return [(HEALTH, health(self.clock["now"]))]

    def close(self) -> None:
        pass


def test_the_feed_job_follows_an_extra_trading_day_written_while_it_runs(
    tmp_path,
    monkeypatch,
    master_fixture,  # noqa: F811
):
    """Saturday 31 Oct 2026, a special session written into the extra-days file at 09:00 while
    the screener runs: the job's price gate reads the day's sessions within 30 s, and the day's
    record has its instants, with no restart."""
    saturday = "2026-10-31"
    calendar = calendar_files(tmp_path, "")
    store = ScreenerStore(tmp_path / "screener.db")
    clock = {"now": ms(saturday, "08:59:50")}
    monkeypatch.setattr(runtime, "FeedLink", lambda *args: _QuietFeed(clock))
    monkeypatch.setattr(runtime.universe, "Master", lambda path: master_fixture)
    service = SimpleNamespace(
        store=store,
        settings=config.Settings.from_env({"SUDARSHAN_SCREENER": "on"}),
        clock=lambda: clock["now"],
        ensure_calendar=lambda: calendar,
        parts={},
    )

    async def main() -> LiveSource:
        job = asyncio.create_task(runtime.run_feed(service, tick_s=0.02))
        try:
            for _ in range(200):
                await asyncio.sleep(0.01)
                if service.parts.get("source") is not None:
                    break
            source = service.parts["source"]
            for _ in range(50):  # the day began: closed
                await asyncio.sleep(0.01)
                if source.market.today:
                    break
            assert source.market.today == 20261031 and source.market.sessions == {}
            rewrite(tmp_path / "extra.txt", f"{saturday}  # a special session\n", 1_800_000_000)
            clock["now"] = ms(saturday, "09:00:25")
            for _ in range(300):  # the record is read on the store thread after the gate moved
                await asyncio.sleep(0.01)
                if source.market.sessions and source.instants is not None:
                    break
            return source
        finally:
            await cancel_and_wait(job)

    try:
        source = asyncio.run(main())
        assert "NSE_EQ" in source.market.sessions, "the gate follows the extra day"
        assert source.instants is not None, "and the day's record has its instants"
    finally:
        store.close()
        store_module.stop()
