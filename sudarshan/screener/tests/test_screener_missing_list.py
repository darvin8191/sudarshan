"""A shipped list whose file is not there (NIFTY 100, 200 and 500 are offered and have no file
yet) must cost only its own screen. Before, ``universe.read_list`` raised FileNotFoundError inside
the build, the build read it as "the master is not ready", and every other screen's universe was
dropped with it: no screen was checked while one such screen was Active.

Review v0.21.0, server L3: the key count asked at save read the same lack as "cannot count", so the
key limit was not enforced for any screen while one Active screen sat on such a list. Such a list
counts 0 keys."""

from __future__ import annotations

import asyncio

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import RELIANCE, SBIN, FakeFeed
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.screener import catalog, config, presets, runtime, screen_ops, spec, universe
from sudarshan.screener import store as store_module
from sudarshan.screener.api import ApiError
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore

DAY = "2026-10-28"
STOCKS = {
    "schema": 1,
    "name": "Stocks",
    "universe": {"kind": "fno_stocks"},
    "run": {"on": "close", "tf": 5},
    "where": {"id": "c1", "left": {"field": "close", "tf": 5}, "op": "gt", "right": {"num": "1"}},
    "target": None,
}


@pytest.fixture
def world(tmp_path, master_fixture):  # noqa: F811
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    now = ms(DAY, "09:14:00")
    source = LiveSource(store, FakeFeed(), master_fixture, settings, lambda: now, Calendar())
    yield store, source, now
    store.close()
    store_module.stop()


def _missing_lists() -> list[str]:
    return [k for k in catalog.INDEX_LISTS if not (universe.LISTS_DIR / f"{k}.txt").is_file()]


def test_a_list_with_no_file_costs_only_its_own_screen(world, caplog):
    store, source, now = world
    volume = presets.preset("volume_spike").spec  # NIFTY 500, checked after the close
    assert volume["universe"] == {"kind": "index_list", "id": "NIFTY500"}

    def fill(tx):
        tx.screen_insert("Stocks", spec.check(STOCKS), "active", now)
        tx.screen_insert(
            "Volume spike", spec.check({"schema": 1, "target": None, **volume}), "active", now
        )

    store.write(OWNER, fill)
    source.new_day(now)
    source.refresh_universes(runtime._active_universes(store), now)
    assert {RELIANCE, SBIN} <= source.keys, "the F&O stocks are followed all the same"
    assert source.master_ready, "a missing list file is not a master that is being downloaded"
    assert [m.symbol for m in source.members({"kind": "fno_stocks"})] == ["RELIANCE", "SBIN"]
    # the screen on the missing list says its own reason and judges nothing
    assert source.members({"kind": "index_list", "id": "NIFTY500"}) == []
    assert "NIFTY 500 has no list of stocks" in caplog.text
    assert "could not be built" not in caplog.text


def test_a_list_with_no_file_is_not_offered_and_is_refused_when_saved():
    missing = _missing_lists()
    assert "NIFTY500" in missing, "this test is to be dropped once the list ships"
    listed = asyncio.run(screen_ops.universes(None, {}))["universes"]
    offered = {u.get("id") for u in listed if u["kind"] == "index_list"}
    assert offered == set(catalog.INDEX_LISTS) - set(missing), "the picker offers what can be built"
    for list_id in missing:
        raw = {"schema": 1, "target": None, **presets.preset("volume_spike").spec,
               "universe": {"kind": "index_list", "id": list_id}}  # fmt: skip
        with pytest.raises(ApiError) as refused:
            screen_ops._spec(raw)
        error = refused.value
        assert (error.code, error.field) == ("refused", "universe")
        assert catalog.INDEX_LISTS[list_id][0] in error.message and "NIFTY 50" in error.message
    screen_ops._spec({**STOCKS, "universe": {"kind": "index_list", "id": "NIFTY50"}})


def test_a_list_with_no_file_counts_no_key_so_the_limit_holds_at_save(world):
    store, source, now = world
    missing = {"kind": "index_list", "id": "NIFTY500"}
    assert "NIFTY500" in _missing_lists(), "this test is to be dropped once the list ships"
    source.new_day(now)
    stocks = asyncio.run(source.keys_with([{"kind": "fno_stocks"}]))
    assert stocks == 2  # RELIANCE and SBIN
    # an Active screen on the missing list beside it: still counted, and the list adds nothing
    assert asyncio.run(source.keys_with([{"kind": "fno_stocks"}, missing])) == stocks
    assert asyncio.run(source.keys_with([missing], {"kind": "fno_stocks"})) == stocks
    assert asyncio.run(source.keys_with([missing])) == 0
