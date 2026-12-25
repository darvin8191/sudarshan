"""M9.9: how far open interest moved over a stretch of today, for each strike or future and for the
calls and puts around the ATM. ``moments`` reads both ends from the day's sealed minutes, so a run
made late, after a restart or in a replay reads what it would have read in time, and a strike whose
figure is not known at one end is Not checked, never measured from another moment."""

from __future__ import annotations

import asyncio
import json
import random
from datetime import date

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import health
from test_screener_lines_live import DAY, NIFTY, STRIKES, ce, pe, world  # noqa: F401
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import chains, check, moments, options, runs, runtime, spec
from sudarshan.screener.bars import Bar, Bars, Sealed
from sudarshan.screener.moments import Moment
from sudarshan.screener.runs import Member
from sudarshan.screener.store import OWNER
from sudarshan.screener.types import (
    NEAR_STRIKES,
    NO_CANDLE,
    NO_DATA,
    NOT_FROM_OPEN,
    PAUSED,
    SHORT_SPAN,
    WARMING,
    Why,
)
from sudarshan.screener.universe import Listing

SESSION = 20261028
KEY = "NSE_FO|1"
MINUTE = 60_000
OPTIONS = {"kind": "options", "underlying": "NIFTY"}


def market(*pauses: Pause) -> Market:
    sessions = sessions_of(date(2026, 10, 28), trading_day=True)
    return Market(SESSION, sessions, 0, {}, Feed("connected", True, 0), tuple(pauses))


def held(rows: dict[str, tuple[int, int, int]], key: str = KEY) -> Bars:
    """Bars at these minutes: {"09:15": (price, open interest, running volume)}."""
    bars = Bars()
    bars.restore(SESSION, [
        Sealed(key, Bar(at := ms(DAY, clock), price, price, price, price, 10, oi, 0, 0, at + 59_000), cum)
        for clock, (price, oi, cum) in rows.items()
    ])  # fmt: skip
    return bars


# ---- one key at a moment -------------------------------------------------------------------------
def test_a_moment_is_the_last_minute_that_ended_by_it():
    bars = held({"09:15": (100, 500, 10), "09:16": (101, 520, 30), "09:20": (99, 610, 90)})
    read = lambda clock: moments.at(bars, KEY, ms(DAY, clock), market())  # noqa: E731
    assert read("09:16") == Moment(ms(DAY, "09:15"), 100, 500, 10)
    assert read("09:17") == Moment(ms(DAY, "09:16"), 101, 520, 30)
    assert read("09:20") == read("09:17"), "no trade since: it stands as it stood"
    assert read("09:21").oi == 610
    assert read("09:15") == Why(NO_CANDLE), "nothing had ended yet"
    assert moments.at(bars, "NSE_FO|2", ms(DAY, "09:20"), market()) == Why(NO_CANDLE)


def test_a_pause_after_the_last_trade_read_leaves_the_moment_unknown():
    bars = held({"09:15": (100, 500, 10), "09:16": (101, 520, 30), "09:30": (99, 610, 90)})
    gap = Pause(ms(DAY, "09:18"), ms(DAY, "09:22"), "feed")
    read = lambda clock: moments.at(bars, KEY, ms(DAY, clock), market(gap))  # noqa: E731
    assert read("09:18").oi == 520, "the pause had not begun"
    assert read("09:25") == Why(PAUSED, (ms(DAY, "09:24"),)), "it may have traded in the pause"
    assert read("09:31").oi == 610, "a trade after the pause carries what the pause hid"
    blip = Pause(ms(DAY, "09:18"), ms(DAY, "09:18:09"), "feed")
    assert moments.at(bars, KEY, ms(DAY, "09:25"), market(blip)).oi == 520, "under 10 s is none"


def test_a_window_reads_both_its_ends_or_says_what_is_missing():
    rows = {f"{9 + m // 60:02d}:{m % 60:02d}": (100 + m, 1000 + m, m) for m in range(15, 61)}
    bars = held(rows)
    then, now = moments.pair(bars, KEY, ("minutes", 15), ms(DAY, "10:00"), market())
    assert (then.oi, now.oi) == (1044, 1059), "the closes of 09:44 and 09:59"
    then, now = moments.pair(bars, KEY, ("open",), ms(DAY, "10:00"), market())
    assert (then.oi, now.oi) == (1015, 1059), "the first minute's close"
    short = moments.pair(bars, KEY, ("minutes", 60), ms(DAY, "10:00"), market())
    assert short == Why(SHORT_SPAN, (60, 44)), "44 minutes since the first one closed"
    assert moments.pair(bars, KEY, ("minutes", 60), ms(DAY, "10:16"), market())[0].oi == 1015
    assert moments.pair(bars, KEY, ("open",), ms(DAY, "09:16"), market()) == Why(WARMING, (2, 1))


def test_since_the_open_reads_a_minute_that_ended_by_0920_and_nothing_later():
    late = held({"09:19": (100, 500, 10), "10:00": (110, 700, 20)})
    then, now = moments.pair(late, KEY, ("open",), ms(DAY, "10:05"), market())
    assert (then.oi, now.oi) == (500, 700)
    later = held({"09:20": (100, 500, 10), "10:00": (110, 700, 20)})
    found = moments.pair(later, KEY, ("open",), ms(DAY, "10:05"), market())
    assert found == Why(NOT_FROM_OPEN, (ms(DAY, "09:20"),))
    # a pause that ate the first minutes leaves a figure from 09:17, which is still the open's
    eaten = Pause(ms(DAY, "09:15"), ms(DAY, "09:17"), "feed")
    held_on = held({"09:17": (100, 500, 10), "10:00": (110, 700, 20)})
    assert moments.pair(held_on, KEY, ("open",), ms(DAY, "10:01"), market(eaten))[0].oi == 500


def test_a_moment_agrees_with_a_scan_of_the_days_minutes():
    rng = random.Random(41)
    for _ in range(300):
        minutes = sorted(rng.sample(range(0, 120), rng.randint(1, 60)))
        start = ms(DAY, "09:15")
        rows = [(start + m * MINUTE, rng.randint(50, 90), rng.randint(1, 999), m) for m in minutes]
        bars = Bars()
        bars.restore(SESSION, [
            Sealed(KEY, Bar(s, p, p, p, p, 1, oi, 0, 0, s + 1000), cum) for s, p, oi, cum in rows
        ])  # fmt: skip
        for _ in range(10):
            by = start + rng.randint(1, 130) * MINUTE
            ended = [r for r in rows if r[0] + MINUTE <= by]
            want = Moment(ended[-1][0], ended[-1][1], ended[-1][2], ended[-1][3]) if ended else None
            got = moments.at(bars, KEY, by, market())
            assert got == (want if want is not None else Why(NO_CANDLE))


# ---- around the money ------------------------------------------------------------------------------
def test_the_strikes_around_the_money_are_all_there_or_none_is_read():
    levels = [100, 200, 300, 400, 500]
    assert options.near_money(levels, 310, 0) == [300]
    assert options.near_money(levels, 350, 1) == [200, 300, 400], "a tie takes the lower strike"
    assert options.near_money(levels, 310, 2) == levels
    assert options.near_money(levels, 390, 2) == Why(NEAR_STRIKES), "one strike above 400"
    assert options.near_money(levels, 90, 1) == Why(NEAR_STRIKES)
    assert options.near_money([], 100, 0) == Why(NEAR_STRIKES)
    assert options.near_money(levels, None, 0) == Why(NO_DATA, ("spot",))


def test_the_changes_of_several_strikes_are_added_before_the_percent_is_taken():
    pairs = [(100, 200), (900, 900)]  # +100% and 0%: together 1,000 to 1,100
    assert options.summed_change(pairs, "atm_oi_change") == 100
    assert options.summed_change(pairs, "atm_oi_change_pct") == 10
    missing = Why(SHORT_SPAN, (30, 12))
    assert options.summed_change([(100, 200), missing], "atm_oi_change") == missing


# ---- a run ------------------------------------------------------------------------------------------
def frames_at(at: int, minute: int, first: int = 0) -> list[tuple[str, dict]]:
    """Calls add 1,000 a minute at 25,500 and nothing elsewhere; puts 2,000 on every strike."""
    out = [(NIFTY, {"ltp": 25510.0, "cp": 25400.0})]
    for strike in STRIKES:
        added = 1000 * minute if strike == 25500 else 0
        out.append((ce(strike), {"ltp": 120.0 + minute, "oi": 100_000 + added, "iv": 0.12}))
        out.append((pe(strike), {"ltp": 110.0, "oi": 200_000 + 2000 * minute, "iv": 0.13}))
    return [(key, {"key": key, "ltt": at, "ltq": 1, "ts_recv": at, **b}) for key, b in out[first:]]


def screen(left: dict, op: str, right: dict, universe: dict = OPTIONS) -> dict:
    return spec.check(
        {
            "name": "OI today",
            "universe": universe,
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": left, "op": op, "right": right}]},
            "target": None,
        }
    )


def drive(source, clock, stored, store, until: str, start: str = "09:15:01") -> None:
    store.write(OWNER, lambda tx: tx.screen_insert("OI", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    source.refresh_universes(specs, clock["now"])
    at = ms(DAY, start)
    clock["now"] = at
    source.on_frame(NIFTY, json.dumps(frames_at(at, 0)[0][1]).encode(), at)
    source.refresh_universes(specs, at, reuse=True)
    _feed(source, clock, at, until)


def _feed(source, clock, at: int, until: str) -> None:
    while at <= ms(DAY, until):
        source.on_frame(HEALTH, health(at), at)
        for key, body in frames_at(at, (at - ms(DAY, "09:15:00")) // MINUTE):
            source.on_frame(key, json.dumps(body).encode(), at)
        clock["now"] = at
        source.persist(source.on_clock(at))
        at += 30_000


def judged(source, stored, boundary: int) -> dict[str, object]:
    plan = spec.compile_plan(stored)
    ctx = source.context(boundary, source.market.today)
    members = source.members(stored["universe"])
    return {j.member.key: j for j in asyncio.run(runs.evaluate(plan, members, source, ctx))}


def shown(found: dict) -> dict[str, str]:
    return {k: j.outcome.values["c1"]["l"] for k, j in found.items() if j.outcome.kind == "hit"}


def test_a_live_run_measures_each_strike_since_the_open_and_over_the_last_minutes(world):  # noqa: F811
    store, source, clock, _ = world
    stored = screen({"oi": "oi_change", "window": {"kind": "open"}}, "gt", {"num": "0"})
    drive(source, clock, stored, store, "09:46:05")
    found = shown(judged(source, stored, ms(DAY, "09:45")))
    # the first minute (09:15) closed at minute 0's figure, 09:44 at minute 29's
    assert found == {ce(25500): "29000", **{pe(s): "58000" for s in STRIKES}}
    last = screen({"oi": "oi_change", "window": {"kind": "minutes", "n": 15}}, "gt", {"num": "0"})
    found = shown(judged(source, last, ms(DAY, "09:45")))
    assert found == {ce(25500): "15000", **{pe(s): "30000" for s in STRIKES}}
    hour = screen({"oi": "oi_change", "window": {"kind": "minutes", "n": 60}}, "gt", {"num": "0"})
    whys = {j.outcome.why for j in judged(source, hour, ms(DAY, "09:45")).values()}
    assert whys == {(Why(SHORT_SPAN, (60, 29)),)}


def test_a_live_run_adds_up_the_calls_and_the_puts_around_the_money(world):  # noqa: F811
    store, source, clock, tmp_path = world
    near = lambda side, each: {"opt": "atm_oi_change", "underlying": "NIFTY", "side": side,  # noqa: E731
                               "strikes": each, "window": {"kind": "minutes", "n": 15}}  # fmt: skip
    stored = screen(near("PE", 1), "gt", near("CE", 1), {"kind": "indices"})
    drive(source, clock, stored, store, "09:46:05")
    values = judged(source, stored, ms(DAY, "09:45"))[NIFTY].outcome.values["c1"]
    assert values["l"] == "90000" and values["r"] == "15000", (
        "three strikes of puts at 30,000 each; of the calls only 25,500 added"
    )
    view = source.context(ms(DAY, "09:45"), source.market.today).options
    asked = next(op for op in chains.operands(spec.compile_plan(stored)) if op.kind == "opt")
    whole = view(asked, None)
    reads = []
    keep = source._moments
    source._moments = lambda *a: reads.append(a) or keep(*a)
    again = source.context(ms(DAY, "09:45"), source.market.today).options
    assert again(asked, None) == whole and again(asked, None) == whole
    assert len(reads) == 3, "one run asks each strike once, however many rows ask the figure"


def test_a_restart_keeps_the_days_open_interest(world):  # noqa: F811
    """The minutes are in the store with their open interest, so a service started again at 10:00
    still measures from the open; what it did not see is Not checked, not guessed."""
    store, source, clock, _ = world
    stored = screen({"oi": "oi_change", "window": {"kind": "open"}}, "gt", {"num": "0"})
    drive(source, clock, stored, store, "09:46:05")
    source.mark_seen(clock["now"])
    from test_screener_feed_runtime import FakeFeed

    from sudarshan.screener.runtime import LiveSource

    clock["now"] = ms(DAY, "10:00:00")
    again = LiveSource(store, FakeFeed(), source.master, source.settings, lambda: clock["now"], Calendar())  # fmt: skip
    again.new_day(clock["now"])
    specs = runtime._active_universes(store)
    again.refresh_universes(specs, clock["now"])
    again.on_frame(NIFTY, json.dumps(frames_at(clock["now"], 45)[0][1]).encode(), clock["now"])
    again.refresh_universes(specs, clock["now"], reuse=True)
    _feed(again, clock, ms(DAY, "10:00:30"), "10:21:05")
    found = shown(judged(again, stored, ms(DAY, "10:20")))
    assert found[ce(25500)] == "64000", "from the first minute, over the stop"
    last = screen({"oi": "oi_change", "window": {"kind": "minutes", "n": 30}}, "gt", {"num": "0"})
    whys = {j.outcome.why[0].code for j in judged(again, last, ms(DAY, "10:20")).values()}
    assert whys == {PAUSED}, "09:50 was inside the stop: nobody saw what it stood at"


def test_a_strike_first_followed_later_has_no_figure_for_the_open(world):  # noqa: F811
    store, source, clock, _ = world
    stored = screen({"oi": "oi_change", "window": {"kind": "open"}}, "gt", {"num": "0"})
    drive(source, clock, stored, store, "11:16:05", start="11:00:01")
    whys = {j.outcome.why for j in judged(source, stored, ms(DAY, "11:15")).values()}
    assert whys == {(Why(NOT_FROM_OPEN, (ms(DAY, "11:00"),)),)}


def test_the_replay_check_measures_the_same(world):  # noqa: F811
    ticks, at = [], ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:46:05"):
        ticks += [(k, at, body) for k, body in frames_at(at, (at - ms(DAY, "09:15:00")) // MINUTE)]
        at += 30_000
    members = [Member(k, f"NIFTY30OCT26{s}{t}", "NFO", "NSE_FO", False)
               for s in STRIKES for k, t in ((ce(s), "CE"), (pe(s), "PE"))]  # fmt: skip
    listings = {m.key: Listing(m.symbol, "NFO", m.key, m.symbol[-2:], strike=int(m.symbol[12:17]) * 100)
                for m in members}  # fmt: skip
    index = Member(NIFTY, "NIFTY", "NSE_INDEX", "NSE_INDEX", False)
    universes = {"options:NIFTY": members, "indices": [index], "bench:NIFTY": [index]}
    near = lambda side: {"opt": "atm_oi_change", "underlying": "NIFTY", "side": side}  # noqa: E731
    row = lambda n, name, stored: {"id": n, "version": 1, "name": name, "spec": stored,  # noqa: E731
                                   "status": "active", "updated_at": ms(DAY, "09:00")}  # fmt: skip
    since = screen({"oi": "oi_change", "window": {"kind": "open"}}, "gt", {"num": "0"})
    screens = [row(1, "Strikes", since),
               row(2, "Around", screen(near("PE"), "gt", near("CE"), {"kind": "indices"}))]  # fmt: skip
    lines = asyncio.run(
        check.replay_day(
            ticks, screens, universes, Calendar(), day=date(2026, 10, 28), listings=listings
        )  # fmt: skip
    )
    at_945 = {line.screen: line for line in lines if line.at == ms(DAY, "09:45")}
    assert (at_945["Strikes"].matched, at_945["Strikes"].not_checked) == (6, 0)
    assert (at_945["Around"].matched, at_945["Around"].not_checked) == (1, 0)


@pytest.mark.parametrize("each", [0, 3])
def test_the_edge_of_the_window_is_said(world, each):  # noqa: F811
    store, source, clock, _ = world
    left = {"opt": "atm_oi_change_pct", "underlying": "NIFTY", "side": "PE", "strikes": each}
    stored = screen(left, "gt", {"num": "0"}, {"kind": "indices"})
    drive(source, clock, stored, store, "09:31:05")
    found = judged(source, stored, ms(DAY, "09:30"))[NIFTY].outcome
    if each == 0:
        assert found.values["c1"]["l"] == "14", "200,000 to 228,000 at the ATM strike"
    else:  # the test's window holds two strikes each side
        assert found.why == (Why(NEAR_STRIKES),)
