"""The day's record keeps every F&O future's closing open interest (M9.25 with M11.11, N6.1).

The build-up board measures today's open interest against the session before today, so the record
follows, inside its window (15:10 to a minute after the OI instant), the nearest future not
expiring that day of every underlying on NFO and of BFO's indices: on an expiry day the next
month, which is tomorrow's nearest. Here, on a master the size of the real F&O list: the set on a
normal day and on an expiry day, a future a screen follows too (claimed and counted once), the
whole record beside a full screens' limit (inside the feed quota of 700), the quota cutting the
futures first and saying so, and a save still judged on the screens' own keys.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date

import pytest
from screener_helpers import ms
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_screener_feed_runtime import FakeFeed, health
from test_screener_key_limit import call, make, on, refused  # noqa: F401  (the fixture)
from test_screener_runtime import Calendar
from test_screener_universe import _row
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from database.symbol import Base
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import config, record, runtime, universe
from sudarshan.screener import store as store_module
from sudarshan.screener.config import MAX_KEYS_DEFAULT
from sudarshan.screener.runtime import FEED_QUOTA, RECORD_FUTURES, LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore

MONDAY, EXPIRY_DAY = "2026-10-26", "2026-10-27"  # the October contracts end on Tue 27 Oct
MONTHS = (("27-OCT-26", "27OCT26"), ("24-NOV-26", "24NOV26"), ("29-DEC-26", "29DEC26"))
#: About the real F&O list: 210 stocks (letters only, so no name reads as part of an expiry).
STOCKS = [f"Q{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(210)]
#: Cash names with no future, for a watchlist screen that fills the screens' limit.
CASH = [f"W{chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(400)]
NFO_INDICES = ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50")
NIFTY, BANK, VIX = "NSE_INDEX|Nifty 50", "NSE_INDEX|Nifty Bank", "NSE_INDEX|India VIX"
FUTURES = {"kind": RECORD_FUTURES}


def _key(exchange: str, under: str, month: int) -> str:
    return f"{'NSE_FO' if exchange == 'NFO' else 'BSE_FO'}|{under}-{month}"


@pytest.fixture(scope="module")
def big_master(tmp_path_factory):
    """Cash, every stock's three months of futures, the indices' futures on NFO and BFO (and one
    BSE stock future, which the board does not list), NIFTY's and BANKNIFTY's options."""
    path = tmp_path_factory.mktemp("master") / "openalgo.db"
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    rows = [_row(name, "NSE", f"NSE_EQ|{name}", "EQ") for name in [*STOCKS, *CASH]]
    rows += [
        _row("NIFTY", "NSE_INDEX", NIFTY, "INDEX"),
        _row("BANKNIFTY", "NSE_INDEX", BANK, "INDEX"),
        _row("INDIAVIX", "NSE_INDEX", VIX, "INDEX"),
    ]
    for exchange, names in (("NFO", [*STOCKS, *NFO_INDICES]), ("BFO", ["SENSEX", "BANKEX", "QAA"])):
        for name in names:
            for month, (expiry, tag) in enumerate(MONTHS):
                key = _key(exchange, name, month)
                rows.append(_row(f"{name}{tag}FUT", exchange, key, "FUT", name, expiry, lot=50))
    for under, spot, step in (("NIFTY", 25_500, 50), ("BANKNIFTY", 57_000, 100)):
        for month, (expiry, tag) in enumerate(MONTHS[:2]):
            for i in range(-30, 31):
                strike = spot + i * step
                for kind in ("CE", "PE"):
                    key = f"NSE_FO|{under}-{month}-{strike}{kind}"
                    rows.append(
                        _row(f"{under}{tag}{strike}{kind}", "NFO", key, kind, under, expiry,
                             strike=float(strike), lot=65)
                    )  # fmt: skip
    session = sessionmaker(bind=engine)()
    session.add_all(rows)
    session.commit()
    session.close()
    engine.dispose()
    return universe.Master(path)


@pytest.fixture
def world(tmp_path, big_master):
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    made: list[LiveSource] = []

    def source(day: str) -> LiveSource:
        made.append(LiveSource(store, FakeFeed(), big_master, settings, lambda: 0, Calendar()))
        start = ms(day, "09:14")
        made[-1].new_day(start)
        asyncio.run(made[-1].read_record())
        return made[-1]

    yield store, source
    store.close()
    store_module.stop()


def _feed(source: LiveSource, at: int, bodies: dict[str, dict]) -> None:
    source.on_frame(HEALTH, health(at), at)
    for key, body in bodies.items():
        frame = {"key": key, "ltt": at, "ltq": 1, "ts_recv": at, **body}
        source.on_frame(key, json.dumps(frame).encode(), at)


def _open_window(source: LiveSource, day: str, specs=(), lists=None) -> None:
    """The feed job's steps: the screens at the start, the window at 15:10, the indices' prices,
    then the record's sets placed on them."""
    source.refresh_universes(list(specs), ms(day, "09:14"), lists=lists, outside=[])
    at = ms(day, "15:10")
    source.refresh_universes(
        list(specs), at, reuse=True, lists=lists, outside=source.record_specs(at)
    )
    _feed(
        source, at + 1000, {NIFTY: {"ltp": 25_510.0}, BANK: {"ltp": 57_020.0}, VIX: {"ltp": 12.5}}
    )
    at += 2000
    assert source.window_due(at), "the record's sets wait for their index's price"
    source.refresh_universes(
        list(specs), at, reuse=True, lists=lists, outside=source.record_specs(at)
    )


def _record_keys(source: LiveSource) -> set[str]:
    names = [FUTURES, *({"kind": "record", "underlying": u} for u in record.UNDERLYINGS)]
    keys = {m.key for spec in names for m in source.members(spec)}
    return keys | {NIFTY, BANK, VIX}


# ---- the set ----------------------------------------------------------------------------------
def test_on_a_normal_day_every_underlying_s_nearest_future_is_in_the_set(big_master):
    members, listings, _ = runtime.universe_of(FUTURES, big_master, date(2026, 10, 26))
    keys = {m.key for m in members}
    assert len(keys) == len(STOCKS) + len(NFO_INDICES) + 2, "the stocks, NFO's indices, BFO's two"
    assert _key("NFO", "QAB", 0) in keys and _key("NFO", "FINNIFTY", 0) in keys
    assert _key("BFO", "SENSEX", 0) in keys and _key("BFO", "BANKEX", 0) in keys
    assert _key("BFO", "QAA", 0) not in keys, "a BSE stock future: the board does not list it"
    assert all(listings[k].kind == "FUT" for k in keys), "each is known to the record's writer"


def test_on_an_expiry_day_the_next_month_is_recorded_and_the_expiring_one_is_not(big_master):
    """The rule that would be wrong here is the screens' nearest not yet past, which on the 27th
    is the contract that ends that day: tomorrow's board would then find no yesterday at all."""
    today = date(2026, 10, 27)
    members, _, _ = runtime.universe_of(FUTURES, big_master, today)
    keys = {m.key for m in members}
    assert _key("NFO", "QAA", 1) in keys and _key("NFO", "QAA", 0) not in keys
    assert all(k.endswith("-1") for k in keys), "every underlying's November contract"
    screens_rule = {m.key for m in universe.futures_of(big_master.rows("NFO", ["FUT"]), today,
                                                        index=False)}  # fmt: skip
    assert _key("NFO", "QAA", 0) in screens_rule, "the screens' rule keeps the expiring one"
    assert not keys & screens_rule


# ---- the window --------------------------------------------------------------------------------
def test_the_whole_record_fits_beside_a_full_screens_limit_inside_the_feed_quota(world):
    """A watchlist screen of 400 cash names fills the screens' default limit of 320; the record's
    keys come beside it and every one is claimed: nothing is left out, and the claim stays inside
    the screener's 700 at the feed."""
    store, source_of = world
    source = source_of(MONDAY)
    lists = {1: [{"symbol": name, "exchange": "NSE"} for name in CASH]}
    _open_window(source, MONDAY, [{"kind": "watchlist", "list_id": 1}], lists)
    record_keys = _record_keys(source)
    assert 300 <= len(record_keys) <= FEED_QUOTA - MAX_KEYS_DEFAULT, len(record_keys)
    assert record_keys <= source.keys, "the whole record is claimed"
    assert len(source.keys) == MAX_KEYS_DEFAULT + len(record_keys) <= FEED_QUOTA
    assert source.record_status()["left_out"] == {}
    later = ms(MONDAY, "15:46:01")
    source.refresh_universes([{"kind": "watchlist", "list_id": 1}], later, reuse=True,
                             lists=lists, outside=source.record_specs(later))  # fmt: skip
    assert len(source.keys) == MAX_KEYS_DEFAULT, "let go a minute after the OI instant"


def test_a_future_a_screen_follows_is_claimed_and_counted_once(world, monkeypatch):
    """With the quota set to exactly the screens' keys and the record's distinct ones, nothing is
    left out: a future both follow takes one place, not two."""
    store, source_of = world
    source = source_of(MONDAY)
    screens = [{"kind": "fno_futures"}]  # every stock's October contract: the record's too
    source.refresh_universes(screens, ms(MONDAY, "09:14"), outside=[])
    screen_keys = set(source.keys)
    assert len(screen_keys) == len(STOCKS) == 210
    at = ms(MONDAY, "15:10")
    record_only = source.record_specs(at)
    probe = LiveSource(store, FakeFeed(), source.master, source.settings, lambda: 0, Calendar())
    probe.new_day(ms(MONDAY, "09:14"))
    asyncio.run(probe.read_record())
    _open_window(probe, MONDAY)
    distinct = screen_keys | _record_keys(probe)
    assert len(distinct) < len(screen_keys) + len(_record_keys(probe)), "they share the futures"
    monkeypatch.setattr(runtime, "FEED_QUOTA", len(distinct))
    source.refresh_universes(screens, at, reuse=True, outside=record_only)
    _feed(source, at + 1000, {NIFTY: {"ltp": 25_510.0}, BANK: {"ltp": 57_020.0}})
    source.refresh_universes(screens, at + 2000, reuse=True, outside=source.record_specs(at + 2000))
    assert source.keys == distinct
    assert source.record_status()["left_out"] == {}, "a shared key was counted twice"


def test_the_quota_cuts_the_futures_first_and_says_how_many(world, monkeypatch, caplog):
    """Never in silence: the journal names the set and the count once, and /health keeps it."""
    store, source_of = world
    source = source_of(MONDAY)
    monkeypatch.setattr(runtime, "FEED_QUOTA", 150)
    with caplog.at_level("INFO", logger="sudarshan.screener"):
        _open_window(source, MONDAY)
    index_sets = {m.key for u in record.UNDERLYINGS
                  for m in source.members({"kind": "record", "underlying": u})}  # fmt: skip
    assert index_sets <= source.keys, "the index sets are kept whole"
    futures = {m.key for m in source.members(FUTURES)}
    left_out = source.record_status()["left_out"]
    assert len(source.keys) == 150
    assert left_out == {"F&O futures": len(futures - source.keys)} and left_out["F&O futures"] > 0
    said = [r.getMessage() for r in caplog.records if "left out" in r.getMessage()]
    assert said and f"F&O futures {left_out['F&O futures']}" in said[-1], said
    # review L6: the first few are named by contract, in the journal and on /health
    named = source.record_status()["left_out_first"]["F&O futures"]
    cut = {m.key: m.symbol for m in source.members(FUTURES) if m.key not in source.keys}
    assert 0 < len(named) <= runtime.LEFT_OUT_NAMED and set(named) <= set(cut.values())
    assert f"the first left out, F&O futures: {', '.join(named)}" in said[-1]
    caplog.clear()
    with caplog.at_level("INFO", logger="sudarshan.screener"):
        again = ms(MONDAY, "15:12")
        source.refresh_universes([], again, reuse=True, outside=source.record_specs(again))
    assert not [r for r in caplog.records if "left out" in r.getMessage()], "the same cut, once"
    assert source.record_status()["left_out"] == left_out


def test_each_future_s_close_is_written_at_the_oi_instant_and_read_the_next_day(world):
    store, source_of = world
    source = source_of(EXPIRY_DAY)
    _open_window(source, EXPIRY_DAY, [{"kind": "fno_futures"}])
    expiring, november = _key("NFO", "QAA", 0), _key("NFO", "QAA", 1)
    assert {expiring, november} <= source.keys, "the screen's contract and the record's"
    heard = ms(EXPIRY_DAY, "15:44:50")
    _feed(source, heard, {expiring: {"ltp": 1500.0, "oi": 900_000},
                          november: {"ltp": 1510.0, "oi": 1_250_000, "vtt": 4_000}})  # fmt: skip
    asyncio.run(source.record_tick(ms(EXPIRY_DAY, "15:45:00") + 500))
    rows = store.read(OWNER, lambda tx: tx.oi_of_session(20261027))
    assert rows.get(november) == 1_250_000
    assert expiring not in rows, "the contract that ended that day is never recorded"
    later = source_of("2026-10-28")
    assert later.prev_oi[november] == 1_250_000, "OI since yesterday reads it the next day"


# ---- the save ----------------------------------------------------------------------------------
def test_a_save_in_the_record_s_window_is_judged_on_the_screens_own_keys(make):  # noqa: F811
    """The record's keys sit beside the screens' limit: they neither make a screen pass it nor
    give it room. A future the record follows in the window still counts for the screen."""
    svc = make(3)
    source = svc.parts["source"]
    at = ms("2026-10-28", "15:20")
    asyncio.run(source.read_record())
    _feed(source, at - 1000, {NIFTY: {"ltp": 25_510.0}, BANK: {"ltp": 57_020.0}})
    source.refresh_universes([], at, outside=source.record_specs(at))
    assert len(source.keys) > 3 and source.members(FUTURES), "the record is followed"
    svc.clock = lambda: at
    assert call(svc, "create", spec=on({"kind": "fno_stocks"}, "Stocks"))["status"] == "active"
    error = refused(svc, "create", spec=on({"kind": "fno_futures"}, "Futures"))
    assert "would follow 4 instruments tick by tick, 1 over its limit of 3" in error.message
