"""A late switch-on and the evening compare (switch-on rehearsal S1, v0.24.0).

The screener switched on for the first time after the open, and a screen made then: every
instrument it follows was first followed at that moment, so the stretch from the open is that
instrument's own pause, and the service rightly leaves the screen's first checks "Not checked"
(the README, Storage). The replay sees the recording whole, matched there, and the evening
``--from-db --compare`` printed DIFFERENT and exited 1 on a day the service got right. Those runs
are now explained as the service's own pauses are, and the compare exits 0 when nothing else
differs. Real LiveSource, Bars, run loop and ScreenerStore over the universe tests' master; the
feed is a fake, the recording a file the replay reads.
"""

from __future__ import annotations

import asyncio
import gzip
import json

from screener_helpers import ms
from test_screener_feed_runtime import FakeFeed, health
from test_screener_runs import SPEC
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import check, config, runner, spec
from sudarshan.screener import store as store_module
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore

DAY = "2026-10-28"
RELIANCE = "NSE_EQ|INE002A01018"
SBIN = "NSE_EQ|INE062A01020"


def write_recording(path) -> list[tuple[str, int, dict]]:
    """RELIANCE and SBIN trading every 30 s from 09:15 to 10:15:35: RELIANCE climbs above 100
    from 09:40, SBIN stays at 80."""
    ticks, vtt = [], {RELIANCE: 0, SBIN: 0}
    for minute in range(61):
        for second in (5, 35):
            at = ms(DAY, "09:15:00") + minute * 60_000 + second * 1000
            for key, ltp in ((RELIANCE, 95.0 + minute * 0.2), (SBIN, 80.0)):
                vtt[key] += 10
                ticks.append((key, at, {"key": key, "ltp": ltp, "ltt": at, "ltq": 1,
                                        "vtt": vtt[key], "cp": 90.0, "ts_recv": at}))  # fmt: skip
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for _, _, frame in ticks:
            handle.write(json.dumps(frame) + "\n")
    return ticks


def switched_on_at(db, master, ticks, at: str) -> list[dict]:
    """The service's day: its first start ever at ``at`` (no seen mark, no bar), the screen made
    at once, then the feed's frames from then on through the real source and run loop, as the
    service's two jobs hand them. Returns the day's run rows."""
    store = ScreenerStore(db)
    started = ms(DAY, at)
    clock = {"now": started}
    try:
        settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
        source = LiveSource(store, FakeFeed(), master, settings, lambda: clock["now"], Calendar())
        source.new_day(started)
        stored = spec.check({**SPEC, "target": None})
        store.write(OWNER, lambda tx: tx.screen_insert(stored["name"], stored, "active", started))
        source.refresh_universes([stored["universe"]], started)
        asyncio.run(source.claim())
        made = runner.Runner(store, source, lambda: clock["now"], Calendar())

        async def second(now: int) -> None:
            clock["now"] = now
            source.persist(source.on_frame(HEALTH, health(now), now) + source.on_clock(now))
            await made.tick(now)

        async def drive() -> None:
            tick_clock = started
            for key, when, frame in ticks:
                if when < started:  # nothing listened before the switch-on
                    continue
                while tick_clock <= when:
                    await second(tick_clock)
                    tick_clock += 1000
                clock["now"] = when
                source.persist(source.on_frame(key, json.dumps(frame).encode(), when))
            for _ in range(8):
                await second(tick_clock)
                tick_clock += 1000

        asyncio.run(drive())
        return store.read(OWNER, lambda tx: tx.runs_session(20261028))
    finally:
        store.close()
        store_module.stop()


def test_a_late_switch_on_passes_its_first_evening_compare(tmp_path, master_fixture):  # noqa: F811
    recording = tmp_path / "2026-10-28.jsonl.gz"
    db = tmp_path / "screener.db"
    runs = switched_on_at(db, master_fixture, write_recording(recording), "09:46:00")
    by_end = {run["candle_end"]: run for run in runs}
    first, second, third = (by_end[ms(DAY, t)] for t in ("09:45", "10:00", "10:15"))
    # the service: what it had not watched from the open is Not checked, never a miss
    assert (first["matched"], first["not_checked"]) == (0, 2), first
    assert (second["matched"], second["not_checked"]) == (0, 2), "the candle holds the gap's end"
    assert (third["matched"], third["entered"], third["not_checked"]) == (1, 1, 0), third

    args = [str(recording), "--from-db", "--db", str(db), "--compare",
            "--holidays", str(tmp_path / "none"), "--extra-days", str(tmp_path / "none2")]  # fmt: skip
    said: list[str] = []
    assert check.main(args, say=said.append) == check.CLEAN, said
    explained = [line for line in said if line.startswith("explained: ")]
    assert len(explained) == 3, said  # 09:45 and 10:00 Not checked; 10:15 who entered
    assert all(
        "the service did not follow this screen's instruments from 09:15 to 09:46 that day" in line
        for line in explained
    ), explained
    assert "2 in this run)" in explained[0] and "2 in this run)" in explained[1]
    assert not any(line.startswith("DIFFERENT") for line in said)
    assert said[-1] == "Replay check: 3 runs compared, all match (3 explained)"

    # another number matched, with nothing left Not checked, is still a difference
    store = ScreenerStore(db)
    try:
        store.write(OWNER, lambda tx: tx.run_finish(third["id"], {}, matched=9))
    finally:
        store.close()
        store_module.stop()
    said = []
    assert check.main(args, say=said.append) == check.DIFFERENT
    assert any(line.startswith("DIFFERENT: ") and "service 9 matched" in line for line in said)


def test_an_instruments_own_pause_explains_only_the_screens_that_look_at_it():
    """The rule as the compare applies it: a gap of screen 1's instruments explains screen 1's
    runs from when it began (Not checked in the run, or the same number matched), and nothing of
    screen 2's; before the gap began it explains nothing."""
    at = ms(DAY, "10:00")

    def line(key: str, matched: int, entered=()) -> check.RunLine:
        return check.RunLine(key, "S", at, matched, tuple(entered), (), 0, False, "", False)

    def live(key: str, matched: int, entered: int, not_checked: int = 0) -> dict:
        return {"run_key": key, "matched": matched, "entered": entered, "exited": 0,
                "marks": {}, "status": "done", "screen_id": int(key.split(":")[0]),
                "not_checked": not_checked}  # fmt: skip

    lines = [line("1:v1:20261028:15:2", 1, ("AAA",)), line("2:v1:20261028:15:2", 1, ("AAA",))]
    rows = [live("1:v1:20261028:15:2", 0, 0, not_checked=2), live("2:v1:20261028:15:2", 0, 0, 2)]
    gap = (ms(DAY, "09:15"), ms(DAY, "09:46"))
    explained, unexplained = check.compare(lines, rows, gaps={1: [gap]})
    assert [text[:18] for text in explained] == ["1:v1:20261028:15:2"]
    assert "from 09:15 to 09:46 that day" in explained[0]
    assert [text[:18] for text in unexplained] == ["2:v1:20261028:15:2"]
    # a gap that began after the run's candle closed explains nothing
    later = (at + 60_000, None)
    assert check.compare(lines[:1], rows[:1], gaps={1: [later]})[1]
    # the same number matched, only who entered differs: explained after the gap
    same = [live("1:v1:20261028:15:2", 1, 0)]
    explained, unexplained = check.compare(lines[:1], same, gaps={1: [gap]})
    assert not unexplained and explained[0].endswith("not checked)")
    # before: every one of them was a difference
    assert len(check.compare(lines, rows)[1]) == 2
