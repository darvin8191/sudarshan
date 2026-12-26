"""The replay check (SV9): a synthetic recording replayed with the tick clock, the runs it prints,
and --compare against a store the real run loop filled from the same ticks (clean, a difference,
an explained difference), with the exit codes the owner's one command relies on."""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

from screener_helpers import ms
from test_screener_feed_runtime import Calendar as _Calendar
from test_screener_runs import SPEC

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import check, runner, spec
from sudarshan.screener import store as store_module
from sudarshan.screener.bars import Bars
from sudarshan.screener.runs import Member
from sudarshan.screener.store import OWNER, ScreenerStore

DAY = "2026-10-28"
A, B = "NSE_EQ|AAA", "NSE_EQ|BBB"


class Calendar(_Calendar):
    pass


def write_recording(path: Path) -> list[tuple[str, int, dict]]:
    """Two stocks trading every 30 s from 09:15 to 10:16: A climbs above 100, B stays below."""
    ticks = []
    vtt = {A: 0, B: 0}
    for minute in range(0, 61):
        for second in (5, 35):
            at = ms(DAY, "09:15:00") + minute * 60_000 + second * 1000
            for key, base in ((A, 95.0), (B, 80.0)):
                vtt[key] += 10
                ltp = base + minute * 0.2 if key == A else base
                frame = {
                    "key": key,
                    "ltp": ltp,
                    "ltt": at,
                    "ltq": 1,
                    "vtt": vtt[key],
                    "cp": 90.0,
                    "ts_recv": at,
                }
                ticks.append((key, at, frame))
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for _, _, frame in ticks:
            handle.write(json.dumps(frame) + "\n")
    return ticks


def test_the_replay_prints_each_run_with_the_tick_clock(tmp_path):
    recording = tmp_path / "2026-10-28.jsonl.gz"
    write_recording(recording)
    spec_file = tmp_path / "screen.json"
    spec_file.write_text(json.dumps({**SPEC, "target": None}))
    said: list[str] = []
    code = check.main(
        [str(recording), "--spec", str(spec_file), "--keys", f"{A},{B}",
         "--holidays", str(tmp_path / "none"), "--extra-days", str(tmp_path / "none2")],
        say=said.append,
    )  # fmt: skip
    assert code == check.CLEAN, said
    runs = [line for line in said if "Above hundred" in line]
    assert len(runs) == 4, said  # 09:30, 09:45, 10:00, 10:15 (the 10:16 tick seals 10:15)
    assert runs[0].startswith("09:30  Above hundred  0 matched  0 entered  0 left")
    assert "No alert: 0 match, 1 needed" in runs[0]
    assert runs[1].startswith(
        "09:45  Above hundred  1 matched  1 entered (AAA)"
    )  # 95 + 29 x 0.2 = 100.8 at 09:44:35
    assert "digest: Alert raised: 1 entered; 1 match now" in runs[1]
    assert runs[2].startswith("10:00  Above hundred  1 matched  0 entered  0 left")
    assert (
        runs[3].startswith("10:15  Above hundred  1 matched  0 entered  0 left")
        and "No alert: nothing new" in runs[3]
    )
    assert said[-1] == "4 runs replayed from 2026-10-28.jsonl.gz"
    missing = check.main(
        [str(tmp_path / "none.jsonl.gz"), "--spec", str(spec_file)], say=said.append
    )
    assert missing == check.CANNOT and said[-1].startswith("No recording")


def test_compare_is_clean_against_the_live_runs_and_names_what_differs(tmp_path):
    recording = tmp_path / "2026-10-28.jsonl.gz"
    ticks = write_recording(recording)
    db = tmp_path / "screener.db"
    store = ScreenerStore(db)
    try:
        stored = spec.check({**SPEC, "target": None})
        screen = store.write(
            OWNER, lambda tx: tx.screen_insert(stored["name"], stored, "active", ms(DAY, "09:00"))
        )
        members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
        store.write(OWNER, lambda tx: tx.universe_replace("fno_stocks", "fno_stocks", [
            {"key": m.key, "symbol": m.symbol, "exchange": m.exchange, "segment": m.segment, "cas": False}
            for m in members
        ], ms(DAY, "09:00")))  # fmt: skip

        # the real run loop over the same ticks, as the service would have run it
        class Source(check.ReplaySource):
            pass

        bars = Bars()
        calendar = Calendar()
        market = check.market_for(
            __import__("datetime").date(2026, 10, 28), calendar, frozenset(), ticks[0][1]
        )
        source = Source(bars, market, {"fno_stocks": members})
        clock = {"now": ticks[0][1]}
        made = runner.Runner(store, source, lambda: clock["now"], calendar)
        tick_clock = ticks[0][1] - ticks[0][1] % 1000

        async def drive():
            nonlocal tick_clock
            for key, at, frame in ticks:
                while tick_clock <= at:
                    clock["now"] = tick_clock
                    source.market = check.Market(
                        *market[:4], check.Feed("replay", True, tick_clock), (), True, frozenset()
                    )
                    bars.on_clock(tick_clock, source.market)
                    await made.tick(tick_clock)
                    tick_clock += 1000
                source.market = check.Market(
                    *market[:4], check.Feed("replay", True, at), (), True, frozenset()
                )
                source.last[key] = frame
                bars.on_tick(frame, at, source.market)
            for _ in range(6):
                clock["now"] = tick_clock
                bars.on_clock(tick_clock, source.market)
                await made.tick(tick_clock)
                tick_clock += 1000

        asyncio.run(drive())
        assert made.made == 4
    finally:
        store.close()
        store_module.stop()

    args = [str(recording), "--from-db", "--db", str(db), "--compare",
            "--holidays", str(tmp_path / "none"), "--extra-days", str(tmp_path / "none2")]  # fmt: skip
    said: list[str] = []
    assert check.main(args, say=said.append) == check.CLEAN, said
    assert said[-1] == "Replay check: 4 runs compared, all match"

    # the service's figures differ on one run: unexplained, exit 1
    store = ScreenerStore(db)
    try:
        run_id = store.read(OWNER, lambda tx: tx.runs_page(screen["id"], None, 1))[0]["id"]
        store.write(OWNER, lambda tx: tx.run_finish(run_id, {}, matched=9))
    finally:
        store.close()
        store_module.stop()
    said = []
    assert check.main(args, say=said.append) == check.DIFFERENT
    assert any(line.startswith("DIFFERENT: ") and "service 9 matched" in line for line in said)
    assert said[-1].startswith("Replay check: 1 difference(s)")

    # the same run marked late by the service: explained, exit 0
    store = ScreenerStore(db)
    try:
        store.write(OWNER, lambda tx: tx.run_finish(run_id, {"late": ms(DAY, "10:20")}, matched=9))
    finally:
        store.close()
        store_module.stop()
    said = []
    assert check.main(args, say=said.append) == check.CLEAN
    assert any(line.startswith("explained: ") and "was late" in line for line in said)
    assert said[-1] == "Replay check: 4 runs compared, all match (1 explained)"
    assert HEALTH  # the recording carries no health frames: the replay counts the feed as healthy


def test_compare_on_a_later_day_starts_with_the_carried_members_and_reads_that_day_only(tmp_path):
    """Release review MEDIUM-11: from day 2 the replay started every screen with no member, so a
    member carried from earlier days read as entered, and every earlier day's run read as one the
    replay did not make: DIFFERENT, exit 1, on a day the service got right."""
    from sudarshan.screener import membership as mem

    recording = tmp_path / "2026-10-28.jsonl.gz"
    ticks = write_recording(recording)
    db = tmp_path / "screener.db"
    store = ScreenerStore(db)
    yesterday = ms("2026-10-27", "15:30")
    try:
        stored = spec.check({**SPEC, "target": None})
        screen = store.write(
            OWNER, lambda tx: tx.screen_insert(stored["name"], stored, "active", yesterday)
        )
        members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
        store.write(OWNER, lambda tx: tx.universe_replace("fno_stocks", "fno_stocks", [
            {"key": m.key, "symbol": m.symbol, "exchange": m.exchange, "segment": m.segment, "cas": False}
            for m in members
        ], ms(DAY, "09:00")))  # fmt: skip
        carried = mem.Row(A, "AAA", "NSE", mem.ACTIVE, first_seen_at=yesterday - 3_600_000,
                          last_seen_at=yesterday, hits=3)  # fmt: skip

        def earlier_day(tx):
            tx.membership_put(
                screen["id"],
                0,
                {n: getattr(carried, n) for n in mem.Row.__dataclass_fields__},
                yesterday,
            )
            run = tx.run_insert({
                "screen_id": screen["id"], "screen_version": 1, "run_key": f"{screen['id']}:v1:20261027:15:24",
                "session": 20261027, "candle_start": yesterday - 900_000, "candle_end": yesterday,
                "ran_at": yesterday + 5000, "status": "done", "engine_version": 1,
            })  # fmt: skip
            tx.run_finish(run["id"], {}, matched=1)

        store.write(OWNER, earlier_day)
        made = drive_live(store, ticks, members)
        assert made.made == 4
        live = store.read(OWNER, lambda tx: tx.runs_session(20261028))
        assert sum(r["entered"] for r in live) == 0, "the carried member entered in the live run"
    finally:
        store.close()
        store_module.stop()

    args = [str(recording), "--from-db", "--db", str(db), "--compare",
            "--holidays", str(tmp_path / "none"), "--extra-days", str(tmp_path / "none2")]  # fmt: skip
    said: list[str] = []
    code = check.main(args, say=said.append)
    assert code == check.CLEAN, said
    assert said[-1] == "Replay check: 4 runs compared, all match"


def drive_live(store, ticks, members):
    """The real run loop over the recording's ticks, as the service would have run it."""
    from datetime import date

    bars = Bars()
    calendar = Calendar()
    market = check.market_for(date(2026, 10, 28), calendar, frozenset(), ticks[0][1])
    source = check.ReplaySource(bars, market, {"fno_stocks": members})
    clock = {"now": ticks[0][1]}
    made = runner.Runner(store, source, lambda: clock["now"], calendar)
    tick_clock = ticks[0][1] - ticks[0][1] % 1000

    def at(moment):
        return check.Market(*market[:4], check.Feed("replay", True, moment), (), True, frozenset())

    async def drive():
        nonlocal tick_clock
        for key, when, frame in ticks:
            while tick_clock <= when:
                clock["now"] = tick_clock
                source.market = at(tick_clock)
                bars.on_clock(tick_clock, source.market)
                await made.tick(tick_clock)
                tick_clock += 1000
            source.market = at(when)
            source.last[key] = frame
            bars.on_tick(frame, when, source.market)
        for _ in range(6):
            clock["now"] = tick_clock
            bars.on_clock(tick_clock, source.market)
            await made.tick(tick_clock)
            tick_clock += 1000

    asyncio.run(drive())
    return made


def test_the_owners_one_command_starts_in_a_fresh_interpreter():
    """``python -m sudarshan.screener.check`` (README, the replay check) imported screen_ops
    first, and screen_ops and dashboard_ops import each other: the command stopped on an
    ImportError before reading anything. A fresh interpreter is the only place it shows, since
    this suite has imported both long before."""
    root = Path(__file__).resolve().parents[3]
    done = subprocess.run(
        [sys.executable, "-m", "sudarshan.screener.check", "--help"],
        cwd=root, capture_output=True, text=True, timeout=120,
        env={**os.environ, "PYTHONPATH": str(root)},
    )  # fmt: skip
    assert done.returncode == 0, done.stderr[-2000:]
    assert "--compare" in done.stdout


def test_the_replay_counts_days_and_reads_expiries_as_the_service_does():
    """M9.13 (GA8.3): the replayed day's sessions from the same calendar, for that session only,
    and a future's expiry from its symbol: an event line judges the same in the replay."""
    from datetime import date

    from sudarshan.screener import events

    day = date(2026, 10, 28)
    days = events.ahead(day, Calendar().is_trading_day)
    market = check.market_for(day, Calendar(), frozenset(), ms(DAY, "09:15"))
    source = check.ReplaySource(Bars(), market, {}, trading_days=days)
    assert days[:3] == (20261028, 20261029, 20261030)
    assert source.context(ms(DAY, "10:15"), 20261028).trading_days == days
    assert source.context(ms(DAY, "10:15"), 20261029).trading_days == ()
    future = Member("NSE_FO|49081", "NIFTY24NOV26FUT", "NFO", "NSE_FO", False)
    plan = spec.compile_plan(spec.check({**SPEC, "universe": {"kind": "fno_futures"}, "where": {
        "id": "c1", "left": {"event": "expiry_days"}, "op": "eq", "right": {"num": "0"}}}))  # fmt: skip
    source.last[future.key] = {"ltp": 100.0, "cp": 99.0}
    assert source.subject(future, plan, ms(DAY, "10:15")).expiry == 20261124


# ---- the replay walks on to the day's last check, and reads the day's record (v0.21.0) ----------
def _day_ticks(until: str, oi: bool = False) -> list[tuple[str, int, dict]]:
    """A and B every 30 s from 09:15 to ``until``; with ``oi``, a rising open interest too."""
    ticks, vtt = [], {A: 0, B: 0}
    at = ms(DAY, "09:15:05")
    while at <= ms(DAY, until):
        for key, ltp in ((A, 101.0), (B, 80.0)):
            vtt[key] += 10
            frame = {"key": key, "ltp": ltp, "ltt": at, "ltq": 1, "vtt": vtt[key], "cp": 90.0,
                     "ts_recv": at}  # fmt: skip
            if oi:
                frame["oi"] = 1200 if key == A else 900
            ticks.append((key, at, frame))
        at += 30_000
    return ticks


def test_the_replay_makes_the_checks_that_come_after_the_last_tick():
    """A recording ends when the exchange stops sending (15:30 here), but the after-close check
    is at 16:05. The replay stopped six seconds after the last tick, so the compare said "the
    service made this run; the replay did not" for every after-close screen, and failed."""
    after = {**SPEC, "name": "Day", "run": {"on": "after_close"}, "target": None,
             "where": {"id": "c1", "left": {"field": "close"}, "op": "gt", "right": {"num": "100"}}}  # fmt: skip
    after.pop("rank")
    screens = [{"id": 1, "version": 1, "name": "Day", "spec": spec.check(after),
                "status": "active", "updated_at": ms(DAY, "09:00")}]  # fmt: skip
    members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
    lines = asyncio.run(
        check.replay_day(_day_ticks("15:29:35"), screens, {"fno_stocks": members}, Calendar())
    )
    assert [line.run_key for line in lines] == ["1:v1:20261028:after_close:0"]
    assert (lines[0].matched, lines[0].entered) == (1, ("AAA",))


def test_the_replay_reads_yesterdays_open_interest_from_the_days_record(tmp_path):
    """ "OI since yesterday's close" is judged live from the record's row of the session before;
    the replay read no record, said Not checked for every instrument, and the compare called
    every run of such a screen (the build-up presets) different."""
    made = ScreenerStore(tmp_path / "screener.db")
    made.write(
        OWNER,
        lambda tx: (
            tx.daily_put("oi_daily", [{"key": A, "session": 20261027, "oi": 1000},
                                      {"key": B, "session": 20261027, "oi": 1000},
                                      {"key": A, "session": 20261026, "oi": 5000}]),
            tx.daily_put("iv_daily", [
                {"underlying": "NIFTY", "session": 20261026, "atm_iv": "0.11", "near_iv": "0.09", "vix": "12.0"},
                {"underlying": "NIFTY", "session": 20261027, "atm_iv": "0.12", "near_iv": "0.10", "vix": "13.0"},
                {"underlying": "NIFTY", "session": 20261028, "atm_iv": "0.50", "near_iv": "0.40", "vix": "30.0"},
            ]),
        ),
    )  # fmt: skip
    made.close()
    store_module.stop()
    engine = check.open_read_only(tmp_path / "screener.db")
    try:
        stored = check._record_from_db(engine, check.date(2026, 10, 28), Calendar())
    finally:
        engine.dispose()
    assert stored["prev_oi"] == {A: 1000, B: 1000}, "the session before's rows only"
    assert stored["iv_history"] == {"NIFTY": (0.11, 0.12)}, "the days before, oldest first"
    assert stored["vix_history"] == (12.0, 13.0) and stored["iv_before"] == {"NIFTY": 0.10}

    grew = {**SPEC, "name": "OI up", "universe": {"kind": "fno_futures"}, "target": None,
            "where": {"id": "c1", "left": {"oi": "oi_change_pct", "window": {"kind": "day"}},
                      "op": "gt", "right": {"num": "10"}}}  # fmt: skip
    grew.pop("rank")
    screens = [{"id": 1, "version": 1, "name": "OI up", "spec": spec.check(grew),
                "status": "active", "updated_at": ms(DAY, "09:00")}]  # fmt: skip
    members = [Member(A, "AAA", "NFO", "NSE_FO"), Member(B, "BBB", "NFO", "NSE_FO")]
    lines = asyncio.run(
        check.replay_day(
            _day_ticks("09:46:05", oi=True),
            screens,
            {"fno_futures": members},
            Calendar(),
            stored=stored,
        )  # fmt: skip
    )
    first = lines[0]
    assert (first.matched, first.not_checked) == (1, 0), check.line_words(first)
    assert first.entered == ("AAA",), "1,200 against yesterday's 1,000 is +20 %; 900 is -10 %"


def test_a_list_checked_on_upstoxs_closing_prices_is_explained_and_no_other_screen():
    """The shares of NIFTY 100, 200 and 500 are not followed tick by tick (M9.2 D4): no recording
    holds them, so the replay finds nothing where the service found matches."""
    key = lambda n: f"{n}:v1:20261028:after_close:0"  # noqa: E731
    lines = [check.RunLine(key(n), "S", ms(DAY, "15:30"), 0, (), (), 500, False, "", False)
             for n in (1, 2)]  # fmt: skip
    rows = [{"run_key": key(n), "matched": 50, "entered": 50, "exited": 0, "marks": {},
             "status": "done", "screen_id": n} for n in (1, 2)]  # fmt: skip
    explained, unexplained = check.compare(lines, rows, listed=frozenset({1}))
    assert len(explained) == len(unexplained) == 1
    assert explained[0].startswith(key(1)) and check.LISTED in explained[0]


def test_a_carried_members_entries_and_exits_are_explained_a_different_match_count_never():
    """The replay starts a member carried from an earlier day as matching, with no miss counted,
    and reads one that left and came back on the replayed day as never carried: the service knew
    how each stood. So on a screen with such members the two can differ in who entered or left
    at the day's first runs with the same number matched, and the compare failed a day the
    service got right. That difference is now explained; a different number matched is not, and
    a screen without earlier members is compared as strictly as before."""

    def line(key: str, matched: int, entered=(), exited=()) -> check.RunLine:
        return check.RunLine(key, "S", ms(DAY, "09:20"), matched, tuple(entered), tuple(exited),
                             0, False, "", False)  # fmt: skip

    def live(key: str, matched: int, entered: int, exited: int) -> dict:
        return {"run_key": key, "matched": matched, "entered": entered, "exited": exited,
                "marks": {}, "status": "done", "screen_id": int(key.split(":")[0])}  # fmt: skip

    lines = [
        line("1:v1:20261028:5:0", 3, entered=("A",)),  # service: 0 entered, 1 left, 3 matched
        line("1:v1:20261028:5:1", 2),  # service: 3 matched
        line("2:v1:20261028:5:0", 3, entered=("A",)),  # a screen with no earlier member
    ]
    rows = [
        live("1:v1:20261028:5:0", 3, 0, 1),
        live("1:v1:20261028:5:1", 3, 0, 0),
        live("2:v1:20261028:5:0", 3, 0, 1),
    ]
    explained, unexplained = check.compare(lines, rows, carried=frozenset({1}))
    assert len(explained) == 1 and explained[0].startswith("1:v1:20261028:5:0")
    assert "members from an earlier day, or ones you pinned" in explained[0]
    assert [text[:17] for text in unexplained] == ["1:v1:20261028:5:1", "2:v1:20261028:5:0"]
    # before: all three were unexplained
    assert len(check.compare(lines, rows)[1]) == 3
    # a run after the service's feed paused, in which it left instruments Not checked: explained
    paused = [{**rows[1], "not_checked": 12, "matched": 0}]
    at = ms(DAY, "09:20")
    explained, unexplained = check.compare(lines[1:2], paused, pauses=[(at - 600_000, at - 60_000)])
    assert (
        not unexplained and "paused at 09:10" in explained[0] and "12 in this run" in explained[0]
    )
    assert check.compare(lines[1:2], paused, pauses=[(at + 60_000, None)])[1], "a later pause"
    # with nothing left Not checked, another number matched is a difference whatever paused
    assert check.compare(lines[1:2], [{**paused[0], "not_checked": 0}], pauses=[(at - 1, at)])[1]
    # after a pause the members' misses differ: who entered or left, the same number matched
    after = [{**rows[0], "not_checked": 0}]
    explained, unexplained = check.compare(lines[:1], after, pauses=[(at - 600_000, at - 60_000)])
    assert not unexplained and "paused at 09:10" in explained[0]


def test_a_screen_made_after_the_replayed_day_is_not_replayed_on_it():
    """``--from-db`` reads the screens as they are now: one made (or changed) after the replayed
    day was replayed over that whole day, and the compare said "the service made no run" for
    each of its checks."""
    row = lambda sid, at: {"id": sid, "version": 1, "name": f"S{sid}", "status": "active",  # noqa: E731
                           "spec": spec.check({**SPEC, "target": None}), "updated_at": at}  # fmt: skip
    screens = [row(1, ms(DAY, "09:00")), row(2, ms("2026-10-29", "08:30"))]
    members = [Member(A, "AAA", "NSE", "NSE_EQ"), Member(B, "BBB", "NSE", "NSE_EQ")]
    lines = asyncio.run(
        check.replay_day(_day_ticks("10:16:05"), screens, {"fno_stocks": members}, Calendar())
    )
    assert lines and {line.run_key.split(":")[0] for line in lines} == {"1"}


def test_the_replay_judges_an_opening_range_line():
    """The replay's context gave no session open, so the opening range read "no data": every
    ORB line was Not checked there, the ORB presets never matched in the replay, and each run
    in which the service matched one read as a difference."""
    orb = {**SPEC, "name": "Over the range", "run": {"on": "close", "tf": 5}, "target": None,
           "where": {"id": "c1", "left": {"field": "close", "tf": 5}, "op": "gt",
                     "right": {"ind": "orb_high", "p": {"minutes": 15}}}}  # fmt: skip
    orb.pop("rank")
    screens = [{"id": 1, "version": 1, "name": "Over the range", "spec": spec.check(orb),
                "status": "active", "updated_at": ms(DAY, "09:00")}]  # fmt: skip
    ticks, vtt = [], 0
    at = ms(DAY, "09:15:05")
    while at <= ms(DAY, "09:46:05"):  # 100 through the opening range, then 103
        vtt += 10
        ltp = 100.0 if at < ms(DAY, "09:35") else 103.0
        ticks.append((A, at, {"key": A, "ltp": ltp, "ltt": at, "ltq": 1, "vtt": vtt, "cp": 90.0,
                              "ts_recv": at}))  # fmt: skip
        at += 30_000
    lines = asyncio.run(
        check.replay_day(
            ticks, screens, {"fno_stocks": [Member(A, "AAA", "NSE", "NSE_EQ")]}, Calendar()
        )
    )
    by_time = {check.words.hm(line.at): line for line in lines}
    assert (by_time["09:35"].matched, by_time["09:35"].not_checked) == (0, 0)
    assert (by_time["09:40"].matched, by_time["09:40"].not_checked) == (1, 0), [
        check.line_words(line) for line in lines
    ]
