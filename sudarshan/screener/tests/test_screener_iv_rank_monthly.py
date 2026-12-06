"""IV rank and percentile, like with like (decided 1 Dec 2026, design rule R3): the stored days a
rank reads are the ATM IV of the nearest monthly expiry at least 2 sessions away, taken at 15:25,
so a live rank reads today's figure on that same expiry's ATM legs. Before, the line read the
nearest (weekly) expiry's window and ranked it among monthly days, and the monthly legs were not
followed during the session at all."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from screener_helpers import ms
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_screener_feed_runtime import FakeFeed, health
from test_screener_runtime import Calendar
from test_screener_universe import _row

from database.symbol import Base
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import chains, config, engine, runtime, screen_ops, spec, universe
from sudarshan.screener import store as store_module
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore

DAY = "2026-10-28"
NIFTY, BANK = "NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank"
STRIKES = range(25800, 26250, 50)
WEEKLY, MONTHLY = "03-NOV-26", "24-NOV-26"  # 24 Nov is November's last expiry: the monthly


def key(expiry: str, strike: int, kind: str) -> str:
    return f"NSE_FO|{'1' if expiry == WEEKLY else '2'}{strike}{0 if kind == 'CE' else 1}"


def legs(strikes) -> set[str]:
    return {key(MONTHLY, s, k) for s in strikes for k in ("CE", "PE")}


RANK = {
    "schema": 1,
    "name": "IV rank",
    "universe": {"kind": "indices"},
    "run": {"on": "close", "tf": 5},
    "where": {"id": "c1", "left": {"opt": "iv_rank", "underlying": "NIFTY"}, "op": "gte",
              "right": {"num": "0"}},
    "target": None,
}  # fmt: skip
#: 19 stored days of the monthly expiry's ATM IV: 0.10, 0.11, ... 0.28.
HISTORY = tuple(round(0.10 + i / 100, 2) for i in range(19))


@pytest.fixture
def world(tmp_path):
    path = tmp_path / "openalgo.db"
    made = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(made)
    session = sessionmaker(bind=made)()
    session.add_all(
        [
            _row("NIFTY", "NSE_INDEX", NIFTY, "INDEX"),
            _row("BANKNIFTY", "NSE_INDEX", BANK, "INDEX"),
        ]
        + [
            _row(
                f"NIFTY{expiry.replace('-', '')}{strike}{kind}",
                "NFO",
                key(expiry, strike, kind),
                kind,
                "NIFTY",
                expiry,
                strike=float(strike),
                lot=65,
            )
            for expiry in (WEEKLY, MONTHLY)
            for strike in STRIKES
            for kind in ("CE", "PE")
        ]  # fmt: skip
    )
    session.commit()
    session.close()
    made.dispose()
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env(
        {"SUDARSHAN_SCREENER": "on", "SUDARSHAN_SCREENER_OPTION_STRIKES": "2"}
    )
    clock = {"now": ms(DAY, "09:14:00")}
    source = LiveSource(
        store, FakeFeed(), universe.Master(path), settings, lambda: clock["now"], Calendar()
    )
    yield store, source, clock
    store.close()
    store_module.stop()


def _frames(source, clock, at: int, spot: float) -> None:
    """Health, the index at ``spot`` and every followed option leg: the weekly's IV 0.10 and
    0.11, the monthly's 0.14 and 0.15 (its ATM IV 0.145)."""
    clock["now"] = at
    source.on_frame(HEALTH, health(at), at)
    body = {"key": NIFTY, "ltp": spot, "cp": 25900.0, "ltt": at, "ts_recv": at}
    source.on_frame(NIFTY, json.dumps(body).encode(), at)
    for leg in sorted(source.keys):
        if not leg.startswith("NSE_FO|"):
            continue
        monthly, put = leg.startswith("NSE_FO|2"), leg.endswith("1")
        iv = (0.14 if monthly else 0.10) + (0.01 if put else 0.0)
        body = {"key": leg, "ltp": 150.0, "oi": 1000, "iv": iv, "ltt": at, "ltq": 1, "ts_recv": at}
        source.on_frame(leg, json.dumps(body).encode(), at)
    source.persist(source.on_clock(at))


def test_a_rank_line_needs_the_monthly_legs_and_not_the_nearest_window():
    plan = spec.compile_plan(spec.check(RANK))
    assert [chains.uni_key(s) for s in chains.needs(plan, RANK["universe"])] == [
        "bench:NIFTY",
        "monthly:NIFTY",
    ]
    both = {**RANK, "where": {"all": [
        RANK["where"],
        {"id": "c2", "left": {"opt": "iv_pct", "underlying": "self"}, "op": "gte", "right": {"num": "0"}},
        {"id": "c3", "left": {"opt": "atm_iv", "underlying": "NIFTY"}, "op": "gt", "right": {"num": "0"}},
    ]}}  # fmt: skip
    names = [chains.uni_key(s) for s in chains.needs(spec.compile_plan(spec.check(both)), both["universe"])]  # fmt: skip
    assert names == ["bench:BANKNIFTY", "bench:NIFTY", "options:NIFTY", "monthly:BANKNIFTY",
                     "monthly:NIFTY"]  # fmt: skip


def test_a_live_rank_reads_the_monthly_atm_iv_and_follows_its_legs(world):
    store, source, clock = world
    stored = spec.check(RANK)
    store.write(OWNER, lambda tx: tx.screen_insert("IV rank", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    source.iv_history = {"NIFTY": HISTORY}
    specs = runtime._active_universes(store)
    assert [chains.uni_key(s) for s in specs] == ["indices", "bench:NIFTY", "monthly:NIFTY"]
    source.refresh_universes(specs, clock["now"])
    assert source.keys == {NIFTY, BANK}, "the legs wait for the index's price"

    at = ms(DAY, "09:15:01")
    _frames(source, clock, at, 26010.0)
    assert source.window_due(at)
    source.refresh_universes(specs, at, reuse=True)
    # the monthly expiry's ATM strike and one each side: six keys, and no weekly strike
    assert source.keys == {NIFTY, BANK} | legs((25950, 26000, 26050))
    asyncio.run(source.claim())
    assert set(source.feed.claims[-1]) == source.keys

    while at <= ms(DAY, "09:31:05"):
        _frames(source, clock, at, 26010.0)
        at += 30_000
    plan = spec.compile_plan(stored)
    boundary = ms(DAY, "09:30")
    nifty = next(m for m in source.members({"kind": "indices"}) if m.key == NIFTY)
    outcome = engine.judge(
        plan, source.subject(nifty, plan, boundary), source.context(boundary, source.market.today)
    )
    assert outcome.kind == "hit", outcome
    # 0.145 among 0.10 .. 0.28: (0.145 - 0.10) / 0.18 = 25 %; the weekly's 0.105 would be 2.78 %
    assert float(outcome.values["c1"]["l"].rstrip("%")) == pytest.approx(25.0, abs=0.01)


def test_the_monthly_legs_follow_the_money_and_do_not_move_on_a_hover(world):
    store, source, clock = world
    store.write(
        OWNER, lambda tx: tx.screen_insert("IV rank", spec.check(RANK), "active", ms(DAY, "09:00"))
    )
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    source.refresh_universes(specs, clock["now"])
    at = ms(DAY, "09:20:00")
    _frames(source, clock, at, 26010.0)
    source.refresh_universes(specs, at, reuse=True)
    assert legs((25950, 26000, 26050)) <= source.keys
    # 26,030: 26,050 is nearer now, but within a quarter strike past the midpoint nothing moves
    _frames(source, clock, at + 60_000, 26030.0)
    assert not source.window_due(at + 60_000)
    # 26,090: three quarters of a strike and more from 26,000: placed again around 26,100
    _frames(source, clock, at + 120_000, 26090.0)
    assert source.window_due(at + 120_000)
    source.refresh_universes(specs, at + 120_000, reuse=True)
    assert legs((26050, 26100, 26150)) <= source.keys
    assert not legs((25950, 26000)) & source.keys, "the strikes left behind are let go"
    assert not source.window_due(at + 180_000)


def test_the_key_limit_counts_the_monthly_legs_when_a_screen_is_saved(world):
    store, source, clock = world
    source.new_day(clock["now"])
    ctx = SimpleNamespace(
        parts={"source": source}, store=store, settings=SimpleNamespace(max_keys=5)
    )
    # the two indices and NIFTY's six monthly legs, counted before the legs are placed
    assert asyncio.run(screen_ops.over_keys(ctx, spec.check(RANK), None)) == (8, 5)
    ctx.settings.max_keys = 8
    assert asyncio.run(screen_ops.over_keys(ctx, spec.check(RANK), None)) is None
