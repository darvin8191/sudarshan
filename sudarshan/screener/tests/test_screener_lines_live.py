"""N3.1: a live run and the replay check read the index candles and the option chains a screen's
lines name. Before, ``LiveSource.context`` and the replay's built ``Context`` without ``bench`` or
``options`` and nothing read ``Plan.uses``, so relative strength said "no index prices yet" and
every option line "option strikes of NIFTY are not followed", whatever the feed carried."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from types import SimpleNamespace

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import FakeFeed, health
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import chains, check, config, engine, options, runtime, screen_ops, spec
from sudarshan.screener import store as store_module
from sudarshan.screener.runs import Member
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.types import NO_DATA, Why
from sudarshan.screener.universe import Listing

DAY = "2026-10-28"
NIFTY, BANK, VIX = "NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank", "NSE_INDEX|India VIX"
STRIKES = (25400, 25450, 25500, 25550, 25600)  # 2 each side of 25,500 (the money at 25,510)


def ce(strike: int) -> str:
    return f"NSE_FO|{1000 + strike}"


def pe(strike: int) -> str:
    return f"NSE_FO|{1000 + strike + 1}"


SCREEN = {
    "schema": 1,
    "name": "Index lines",
    "universe": {"kind": "indices"},
    "run": {"on": "close", "tf": 5},
    "where": {"all": [
        {"id": "c1", "left": {"opt": "pcr", "underlying": "NIFTY"}, "op": "gt", "right": {"num": "1"}},
        {"id": "c2", "left": {"ind": "rs", "p": {"index": "NIFTY50", "n": 2}, "tf": 5}, "op": "gt",
         "right": {"num": "-100"}},
        {"id": "c3", "left": {"opt": "straddle", "underlying": "NIFTY"}, "op": "gt", "right": {"num": "0"}},
        {"id": "c4", "left": {"opt": "iv_change", "underlying": "NIFTY", "tf": 5}, "op": "gt",
         "right": {"num": "-100"}},
        {"id": "c5", "left": {"opt": "max_pain", "underlying": "NIFTY"}, "op": "gt", "right": {"num": "0"}},
    ]},
    "target": None,
}  # fmt: skip


def frames_at(at: int, minute: int) -> list[tuple[str, dict]]:
    """Every followed key's frame at ``at``: the indices climbing (BANKNIFTY faster), each
    strike with OI (puts 1.5 times the calls), IV rising a little each minute, and a price."""
    step = minute * 2 + (1 if at % 60_000 >= 30_000 else 0)
    out = [
        (NIFTY, {"ltp": 25510.0 + step, "cp": 25400.0}),
        (BANK, {"ltp": 57000.0 + 5 * step, "cp": 56900.0}),
        (VIX, {"ltp": 12.5, "cp": 12.0}),
    ]
    for strike in STRIKES:
        for key, oi, price in ((ce(strike), 1000, 120.0), (pe(strike), 1500, 110.0)):
            out.append((key, {"ltp": price + step / 10, "oi": oi, "iv": 0.12 + minute / 1000}))
    return [(key, {"key": key, "ltt": at, "ltq": 1, "ts_recv": at, **body}) for key, body in out]


@pytest.fixture
def world(tmp_path, master_fixture):  # noqa: F811
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env(
        {"SUDARSHAN_SCREENER": "on", "SUDARSHAN_SCREENER_OPTION_STRIKES": "2"}
    )
    clock = {"now": ms(DAY, "09:14:00")}
    source = LiveSource(
        store, FakeFeed(), master_fixture, settings, lambda: clock["now"], Calendar()
    )
    yield store, source, clock, tmp_path
    store.close()
    store_module.stop()


def _trade(source, clock, until: str) -> None:
    """Health and every key's frames twice a minute from 09:15 to ``until``, the clock with them."""
    at = ms(DAY, "09:15:01")
    while at <= ms(DAY, until):
        source.on_frame(HEALTH, health(at), at)
        minute = (at - ms(DAY, "09:15:00")) // 60_000
        for key, body in frames_at(at, minute):
            source.on_frame(key, json.dumps(body).encode(), at)
        clock["now"] = at
        source.persist(source.on_clock(at))
        at += 30_000


def test_a_live_run_reads_the_index_and_the_chain_its_lines_name(world):
    store, source, clock, tmp_path = world
    stored = spec.check(SCREEN)
    store.write(
        OWNER, lambda tx: tx.screen_insert("Index lines", stored, "active", ms(DAY, "09:00"))
    )
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    # Plan.uses is read: the index RS names, the NIFTY window and its index are followed
    assert [chains.uni_key(s) for s in specs] == ["indices", "bench:NIFTY", "options:NIFTY"]
    source.refresh_universes(specs, clock["now"])
    assert NIFTY in source.keys and BANK in source.keys
    assert source.members({"kind": "options", "underlying": "NIFTY"}) == [], "waits for a price"

    at = ms(DAY, "09:15:01")
    source.on_frame(NIFTY, json.dumps(frames_at(at, 0)[0][1]).encode(), at)
    assert source.window_due(at)
    source.refresh_universes(specs, at, reuse=True)
    window = {ce(s) for s in STRIKES} | {pe(s) for s in STRIKES}
    assert window <= source.keys, "the window is claimed with the screens' keys"
    asyncio.run(source.claim())
    assert window | {NIFTY, BANK} <= set(source.feed.claims[-1])

    _trade(source, clock, "09:31:05")
    plan = spec.compile_plan(stored)
    boundary = ms(DAY, "09:30")
    bank = next(m for m in source.members({"kind": "indices"}) if m.key == BANK)
    subject = source.subject(bank, plan, boundary)
    assert subject.underlying == "BANKNIFTY"
    outcome = engine.judge(plan, subject, source.context(boundary, source.market.today))
    assert outcome.kind == "hit", outcome
    assert outcome.values["c1"]["l"] == "1.5", "puts 7,500 over calls 5,000 on the 5 strikes"
    assert outcome.values["c5"]["l"] == "25,500" or outcome.values["c5"]["l"].startswith("25")

    # the replay check reads the same universes back from screener.db, with their strikes
    db = check.open_read_only(tmp_path / "screener.db")
    try:
        found, listings = check._lines_universes_from_db(db, ["bench:NIFTY", "options:NIFTY"])
    finally:
        db.dispose()
    assert [m.key for m in found["bench:NIFTY"]] == [NIFTY]
    assert {listings[ce(25500)].kind, listings[pe(25500)].kind} == {"CE", "PE"}
    assert listings[ce(25500)].strike == 2550000


def test_without_the_feed_the_lines_say_what_is_missing_never_a_figure(world):
    store, source, clock, _ = world
    stored = spec.check(SCREEN)
    store.write(
        OWNER, lambda tx: tx.screen_insert("Index lines", stored, "active", ms(DAY, "09:00"))
    )
    source.new_day(clock["now"])
    source.refresh_universes(runtime._active_universes(store), clock["now"])
    plan = spec.compile_plan(stored)
    ctx = source.context(ms(DAY, "09:30"), source.market.today)
    pcr = next(op for op in chains.operands(plan) if getattr(op, "what", "") == "pcr")
    view = ctx.options or options.View()  # as the engine reads a context without one
    assert view(pcr, None) == Why("no_options", ("NIFTY",)), "the window waits for a price"


def test_the_key_limit_counts_the_window_and_the_index_a_screen_reads(world):
    store, source, clock, _ = world
    source.new_day(clock["now"])
    stored = spec.check(SCREEN)
    plain = spec.check({**SCREEN, "where": SCREEN["where"]["all"][1]})  # relative strength only
    ctx = SimpleNamespace(
        parts={"source": source}, store=store, settings=SimpleNamespace(max_keys=5)
    )
    # the two indices, then NIFTY's window (2 each side: 10 keys) and its index, counted at save
    assert asyncio.run(screen_ops.over_keys(ctx, stored, None)) == (12, 5)
    assert asyncio.run(screen_ops.over_keys(ctx, plain, None)) is None


def test_the_replay_check_judges_the_index_and_option_lines_on_a_recorded_day():
    ticks = []
    at = ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:31:05"):
        minute = (at - ms(DAY, "09:15:00")) // 60_000
        ticks += [(key, at, body) for key, body in frames_at(at, minute)]
        at += 30_000
    index = lambda key, symbol: Member(key, symbol, "NSE_INDEX", "NSE_INDEX", False)  # noqa: E731
    members = [Member(k, f"NIFTY30OCT26{s}{t}", "NFO", "NSE_FO", False)
               for s in STRIKES for k, t in ((ce(s), "CE"), (pe(s), "PE"))]  # fmt: skip
    listings = {m.key: Listing(m.symbol, "NFO", m.key, m.symbol[-2:], strike=int(m.symbol[12:17]) * 100)
                for m in members}  # fmt: skip
    universes = {
        "indices": [index(NIFTY, "NIFTY"), index(BANK, "BANKNIFTY")],
        "bench:NIFTY": [index(NIFTY, "NIFTY")],
        "options:NIFTY": members,
    }
    screens = [{"id": 1, "version": 1, "name": "Index lines", "spec": spec.check(SCREEN),
                "status": "active", "updated_at": ms(DAY, "09:00")}]  # fmt: skip
    lines = asyncio.run(
        check.replay_day(
            ticks, screens, universes, Calendar(), day=date(2026, 10, 28), listings=listings
        )  # fmt: skip
    )
    at_930 = next(line for line in lines if line.at == ms(DAY, "09:30"))
    assert (at_930.matched, at_930.not_checked) == (2, 0), check.line_words(at_930)
