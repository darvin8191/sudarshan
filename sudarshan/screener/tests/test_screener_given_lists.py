"""A NIFTY list from the owner's own file, from the first look to the check after the close (M9.2 D4):
looked up in the contract list, kept once he agrees and there after a restart, offered as a
universe, followed by nothing, judged on Upstox's closing prices with the earlier days in front."""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import past_fakes as pf
import pytest
from past_fakes import ms
from test_screener_closes import CLOSE_AT, Upstox, answer, quote
from test_screener_feed_runtime import FakeFeed
from test_screener_past_figures import weekdays

from sudarshan.screener import (
    config,
    list_ops,
    lists,
    presets,
    runtime,
    screen_ops,
    spec,
    universe,
    words,
)  # fmt: skip
from sudarshan.screener import store as store_module
from sudarshan.screener.api import ApiError
from sudarshan.screener.history import governor as gov
from sudarshan.screener.history import reader as past_reader
from sudarshan.screener.history.book import Book
from sudarshan.screener.history.days import Day
from sudarshan.screener.history.rows import OK, Read
from sudarshan.screener.ops import REGISTRY
from sudarshan.screener.runner import Runner
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.types import OVER_LIMIT
from sudarshan.watchlists.presets import typed_lists

NIFTY500 = {"kind": "index_list", "id": "NIFTY500"}
NIFTY100 = {"kind": "index_list", "id": "NIFTY100"}
FIFTY = universe.read_list("NIFTY50")  # every list the owner gives holds them
NAMES = [*FIFTY, *(f"SHARE{n:03d}" for n in range(50, 500))]
SPIKE = presets.preset("volume_spike").spec
ALL_DAY = {
    "name": "All day", "universe": {"kind": "fno_stocks"}, "run": {"on": "close", "tf": 5},
    "where": {"id": "c1", "left": {"field": "close", "tf": 5}, "op": "gt", "right": {"num": "1"}},
}  # fmt: skip


class Master(pf.FakeMaster):
    """500 shares, NIFTY 50's first, 40 of those F&O stocks."""

    def __init__(self):
        super().__init__()
        self.stocks = {name: f"NSE_EQ|INE{n:03d}A01010" for n, name in enumerate(NAMES)}
        self.fno = set(NAMES[:40])

    def rows(self, exchange, kinds=None):
        found = super().rows(exchange, kinds)
        return [r for r in found if exchange != "NFO" or r.underlying in self.fno]


class Ctx(SimpleNamespace):
    def screens_changed(self):
        self.moved += 1


@pytest.fixture
def world(tmp_path):
    store = ScreenerStore(tmp_path / "screener.db")
    settings = replace(
        config.Settings.from_env({"SUDARSHAN_SCREENER": "on"}), openalgo_db=tmp_path / "none.db"
    )
    calendar, clock = pf.calendar_at(tmp_path), SimpleNamespace(now=ms(2026, 12, 22, 9, 14))
    source = runtime.LiveSource(store, FakeFeed(), Master(), settings, lambda: clock.now, calendar)
    given = lists.Lists(tmp_path / "universes")
    source.lists = given
    ctx = Ctx(store=store, settings=settings, clock=lambda: clock.now, moved=0,
              parts={"source": source, "lists": given}, enabled=True)  # fmt: skip
    yield SimpleNamespace(store=store, source=source, clock=clock, ctx=ctx, lists=given,
                          folder=tmp_path / "universes", calendar=calendar)  # fmt: skip
    store.close()
    store_module.stop()


def op(world, name: str, **args):
    return asyncio.run(REGISTRY[name](world.ctx, args))


def refusal(world, name: str, **args) -> ApiError:
    with pytest.raises(ApiError) as said:
        op(world, name, **args)
    return said.value


def give(world, list_id="NIFTY500", names=NAMES, as_of="2026-12-20"):
    return op(world, "list_keep", list=list_id, symbols=list(names), as_of=as_of)


def active(world, *stored) -> None:
    def fill(tx):
        for raw in stored:
            made = spec.check({"schema": 1, "target": None, **raw})
            tx.screen_insert(made["name"], made, "active", world.clock.now)

    world.store.write(OWNER, fill)


def build(world) -> None:
    world.source.new_day(world.clock.now)
    world.source.refresh_universes(runtime._active_universes(world.store), world.clock.now)


# ---- the two steps ---------------------------------------------------------------------------------
def test_the_first_look_says_what_was_found_and_what_not_and_keeps_nothing(world):
    names = [*NAMES[:497], "RENAMED", "DUMMY1"]
    found = op(
        world, "list_check", list="NIFTY500", symbols=names, bad=2, bad_lines=[7, 9], repeated=1
    )
    assert (found["found"], found["missing"]) == (497, ["RENAMED", "DUMMY1"])
    said = " ".join(found["lines"])
    assert "497 shares are on today's contract list" in said and "RENAMED, DUMMY1" in said
    assert (
        "2 lines without a readable symbol left out (lines 7, 9)" in said
        and "1 line repeats" in said
    )
    # 457 of them are no F&O stocks, and all of them would be past the 320 the screener may follow
    assert "457 shares are no F&O stocks" in " ".join(found["cost"])
    assert "follows 320 instruments at most" in " ".join(found["cost"])
    assert world.lists.kept == {} and not world.folder.exists() and found["kept"]["as_of"] is None
    assert world.store.read(OWNER, lambda tx: tx.meta_get("nifty_list:NIFTY500")) is None


def test_a_list_is_kept_once_he_agrees_and_is_there_after_a_restart(world):
    answered = give(world, names=[*NAMES[:499], "RENAMED"])
    card = next(c for c in answered["given"] if c["id"] == "NIFTY500")
    assert card["line"] == "500 shares, list of 20 Dec 2026." and not card["old"]
    assert world.ctx.moved == 1, "a screen that looks at it is built again at once"
    again = lists.Lists(world.folder)
    again.load(world.store)
    assert again.kept["NIFTY500"].symbols[-1] == "RENAMED", "kept though the contract list lacks it"
    assert again.kept["NIFTY500"].as_of == date(2026, 12, 20)
    assert again.there() == {"NIFTY50", "NIFTYBANK", "NIFTY500"}


def test_the_watchlist_reads_the_same_list_and_a_lost_copy_is_written_again(world, monkeypatch):
    monkeypatch.setenv("SUDARSHAN_SCREENER_STATE_DIR", str(world.folder.parent))
    monkeypatch.setenv("SUDARSHAN_UNIVERSES_DIR", str(world.folder.parent / "typed"))
    entry = next(s for s in typed_lists.SPECS if s.id == "nifty500")
    assert typed_lists.load(entry) is None
    give(world)
    read = typed_lists.load(entry).typed
    assert (list(read.symbols), read.as_of, read.problems) == (NAMES, "2026-12-20", ())
    (world.folder / "NIFTY500.txt").write_text("# as of 2020-01-01\nOTHER\n")
    lists.Lists(world.folder).load(world.store)
    assert list(typed_lists.load(entry).typed.symbols) == NAMES, "the store is the truth"
    assert [p.name for p in world.folder.iterdir()] == ["NIFTY500.txt"], (
        "no half-written file stays"
    )


def test_what_cannot_be_kept_is_refused_in_words_and_nothing_is_kept(world):
    good = {"list": "NIFTY500", "symbols": NAMES, "as_of": "2026-12-20"}
    for changed in ({"symbols": NAMES[:50]}, {"symbols": [*NAMES, "<b>"]}, {"list": "NIFTY50"},
                    {"list": None}, {"as_of": "2026-12-23"}, {"as_of": "2019-01-01"},
                    {"as_of": "20-12-2026"}, {"as_of": None}, {"as_of": 20261220}):  # fmt: skip
        error = refusal(world, "list_keep", **{**good, **changed})
        assert error.code == "bad_request" and error.message.endswith(".")
    others = [*FIFTY, *(f"OTHER{n}" for n in range(450))]
    strange = refusal(world, "list_keep", **{**good, "symbols": others})
    assert strange.code == "refused" and "Only 50 of the 500 symbols" in strange.message
    world.source.master.status = ("downloading", None)
    assert refusal(world, "list_keep", **good).message == words.LIST_LATER
    world.source.master.status, world.source.master.stocks = ("success", "2"), {}
    assert refusal(world, "list_check", **good).message == words.LIST_LATER
    assert world.lists.kept == {} and world.ctx.moved == 0


@pytest.mark.parametrize("missing", [5, 6, 50])
def test_the_file_of_another_index_of_the_same_size_is_refused_at_both_steps(world, missing):
    """NIFTY Midcap 100 has as many shares as NIFTY 100 and none of NIFTY 50 (review of v0.29.0, 5).
    A few of the shipped fifty may have changed since."""
    names = [*FIFTY[missing:], *NAMES[50 : 100 + missing]]
    given = {"list": "NIFTY100", "symbols": names, "as_of": "2026-12-20"}
    if missing == 5:
        assert op(world, "list_check", **given)["found"] == 100
        op(world, "list_keep", **given)
        assert len(world.lists.kept["NIFTY100"].symbols) == 100
        return
    for step in ("list_check", "list_keep"):
        error = refusal(world, step, **given)
        held = 50 - missing or "none"
        assert error.code == "bad_request" and error.message == (
            f"This file has {held} of the 50 shares of NIFTY 50, and NIFTY 100 holds them all, so it "
            "is the file of another index. Choose the file of the NIFTY 100."
        )
    assert world.lists.kept == {}


def test_a_kept_list_stays_when_the_shipped_nifty_50_changes(world, monkeypatch):
    give(world)
    monkeypatch.setattr(universe, "read_list", lambda *_: [f"NEW{n}" for n in range(50)])
    again = lists.Lists(world.folder)
    again.load(world.store)
    assert len(again.kept["NIFTY500"].symbols) == 500


def test_a_list_that_cannot_be_read_back_is_to_be_given_again(world, caplog):
    give(world)
    world.store.write(
        OWNER, lambda tx: tx.meta_set("nifty_list:NIFTY500", '{"symbols":["<b>"]}', 1)
    )
    again = lists.Lists(world.folder)
    again.load(world.store)
    assert again.kept == {} and "give its file again" in caplog.text


# ---- offered ---------------------------------------------------------------------------------------
def test_it_is_offered_with_its_age_and_refused_while_it_is_not_there(world):
    raw = {"schema": 1, "target": None, **SPIKE}
    with pytest.raises(ApiError) as said:
        screen_ops._spec(raw, world.ctx)
    assert "Library tab, under NIFTY lists" in said.value.message
    assert not any(u.get("id") == "NIFTY500" for u in op(world, "universes")["universes"])
    give(world, as_of="2026-06-05")
    option = next(u for u in op(world, "universes")["universes"] if u.get("id") == "NIFTY500")
    assert "after the close" in option["note"] and "200 days old" not in option["note"]
    assert screen_ops._spec(raw, world.ctx)[0]["universe"] == NIFTY500
    world.clock.now += 24 * 3_600_000  # 201 days: older than 200
    option = next(u for u in op(world, "universes")["universes"] if u.get("id") == "NIFTY500")
    assert "It is 201 days old" in option["note"] and "give the new file" in option["note"]


def test_the_volume_spike_waits_for_its_list_and_for_nothing_else(world):
    kept = {"past_sessions": 200, "sessions_15": 0}
    card = lambda there: next(  # noqa: E731
        c for c in presets.library(recorded=kept, lists=there) if c["key"] == "volume_spike"
    )
    assert card(())["reason"] == presets.WAITS_LIST and not card(())["usable"]
    assert card(world.lists.there())["reason"] == presets.WAITS_LIST
    give(world)
    assert card(world.lists.there())["usable"] and card(world.lists.there())["reason"] is None
    off = {c["key"]: c for c in presets.library(recorded={}, lists=("NIFTY500",))}
    assert off["volume_spike"]["reason"] == presets.WAITS_PAST_ONLY
    none = {
        c["key"]: c for c in presets.library(recorded={"past_sessions": 5}, lists=("NIFTY500",))
    }
    assert none["volume_spike"]["reason"] == presets.PAST_COMING


# ---- followed by nothing ---------------------------------------------------------------------------
def test_its_shares_take_no_place_on_the_feed_and_none_of_the_limit(world):
    give(world)
    active(world, SPIKE)
    build(world)
    source = world.source
    assert len(source.members(NIFTY500)) == 500 and source.keys == frozenset()
    assert len(source.listed()) == 500 and source.followed() == []
    assert asyncio.run(source.keys_with([NIFTY500])) == 0
    assert asyncio.run(source.keys_with([NIFTY500], {"kind": "fno_stocks"})) == 40
    assert asyncio.run(source.keys_with([NIFTY100])) == 0, "one that is not here follows nothing"
    # a share another screen follows stays with its ticks
    active(world, ALL_DAY)
    build(world)
    assert len(source.keys) == 40 and len(source.followed()) == 40 and len(source.listed()) == 460


def test_a_share_past_the_limit_of_another_screen_is_judged_here_all_the_same(world):
    give(world)
    active(world, SPIKE, ALL_DAY)
    world.source.settings = replace(world.source.settings, max_keys=10)
    build(world)
    source, past = world.source, world.source.members(NIFTY500)[39]
    assert len(source.keys) == 10 and len(source.listed()) == 490
    source.closes._ask = Upstox()
    asyncio.run(source.closes.read([past.key], source.market.today, lambda: CLOSE_AT))
    with_past(world, [past.key])
    all_day, spike = (
        spec.compile_plan({"schema": 1, "target": None, **s}) for s in (ALL_DAY, SPIKE)
    )
    assert source.subject(past, all_day, CLOSE_AT).code == OVER_LIMIT
    assert source.subject(past, spike, CLOSE_AT).cp == 9_900


def test_the_earlier_days_of_a_paused_nifty_500_screen_are_kept(world):
    """While it is paused, or a restarted service has not built its universes yet, nobody asks for
    its shares: letting go of most of them each time would read them all over again."""
    past = past_reader.Reader(world.store, None, calendar=world.calendar, hours=None,
                              clock=world.ctx.clock)  # fmt: skip
    day = [Day(20261221, 9_900, 9_900, 9_900, 9_900, 1_000)]
    for name in NAMES[:300]:
        past.book.put(Read(name, name, OK, read_at=world.clock.now), day)
    asyncio.run(past._forget(world.clock.now))
    assert len(past.book.reads()) == 300


def test_a_new_file_moves_the_screen_that_looks_at_it(world):
    give(world)
    active(world, SPIKE)
    build(world)
    newer = [*FIFTY, *NAMES[70:480]]
    give(world, names=newer, as_of="2026-12-21")
    specs = runtime._active_universes(world.store)
    world.source.refresh_universes(specs, world.clock.now, reuse=True)
    assert [m.symbol for m in world.source.members(NIFTY500)] == newer
    before = world.source.members(NIFTY500)
    world.source.refresh_universes(specs, world.clock.now, reuse=True)
    assert world.source.members(NIFTY500) is before, "and once only"


def test_its_earlier_days_are_read_after_the_others_by_the_day_only(world):
    give(world)
    active(world, SPIKE)
    build(world)
    source = world.source
    wanted = past_reader.wanted_of(
        source.master, date(2026, 12, 22), source.followed(), [("NSE_EQ|X", "OLD")], source.listed()
    )
    by_day = [w for w in wanted if w.days_only]
    assert len(wanted) == 504 and wanted[-461:] == by_day and len(by_day) == 461  # and OLD
    assert not any(w.days_only for w in wanted[:43]) and len(wanted) <= past_reader.LIMIT


# ---- the check after the close ---------------------------------------------------------------------
def with_past(world, keys) -> None:
    book = Book()
    book.on = True
    days = [Day(s, 9_900, 9_900, 9_900, 9_900, 1_000) for s in weekdays(20261221, 60)]
    for key in keys:
        book.put(Read(key, key, OK, complete_to=20261221), days)
    world.source.past = lambda: book


def spiking(upstox_keys) -> dict:
    """Every tenth share trades five times its usual volume and closes higher; one did not trade."""

    def one(n, key):
        if n == 7:
            return quote(key, volume=0)
        return quote(key, volume=5_000 if n % 10 == 0 else 1_100)

    return answer(*(one(n, key) for n, key in enumerate(upstox_keys)))  # fmt: skip


async def tick(world) -> list[dict]:
    if world.runner is None:
        world.runner = Runner(world.store, world.source, world.ctx.clock, world.calendar)
    await world.runner.tick()
    return world.store.read(OWNER, lambda tx: tx.runs_page_all(9))


@pytest.fixture
def evening(world):
    give(world)
    active(world, SPIKE)
    build(world)
    keys = [m.key for m in world.source.members(NIFTY500)]
    with_past(world, keys)
    world.keys, world.runner, world.clock.now = keys, None, CLOSE_AT
    return world


def test_the_volume_spike_is_judged_over_500_shares_on_one_call(evening):
    upstox = Upstox(spiking(evening.keys))
    evening.source.closes._ask = upstox
    evening.clock.now = CLOSE_AT - 1
    assert asyncio.run(tick(evening)) == [] and upstox.asked == [], "never before 16:05"
    evening.clock.now = CLOSE_AT
    (run,) = asyncio.run(tick(evening))
    assert [len(keys) for keys in upstox.asked] == [500]
    assert (run["status"], run["matched"], run["not_checked"]) == ("done", 50, 1)
    values = evening.store.read(OWNER, lambda tx: tx.run_values(run["id"]))
    values = {k: json.loads(v) if isinstance(v, str) else v for k, v in values.items()}
    assert values[evening.keys[10]]["c1"]["l"] == "5000"
    assert "did not trade today" in json.dumps(values)
    assert asyncio.run(tick(evening)) == [run] and len(upstox.asked) == 1


def test_the_check_waits_for_prices_that_do_not_come_and_is_made_when_they_do(evening):
    upstox = Upstox(gov.NoAnswer(gov.BUSY, "busy"), spiking(evening.keys))
    evening.source.closes._ask = upstox
    assert asyncio.run(tick(evening)) == [], "not recorded as a day with nothing checked"
    evening.clock.now += 30_000
    assert asyncio.run(tick(evening)) == [] and len(upstox.asked) == 1
    evening.clock.now += 31_000
    (run,) = asyncio.run(tick(evening))
    assert run["matched"] == 50 and len(upstox.asked) == 2


def test_after_a_while_the_check_is_made_without_them_and_says_why(evening):
    evening.source.closes._ask = Upstox(*[gov.NoAnswer(gov.GONE, "gone")] * 60)
    for _minute in range(25):
        assert asyncio.run(tick(evening)) == []
        evening.clock.now += 60_000
    (run,) = asyncio.run(tick(evening))
    assert (run["matched"], run["not_checked"]) == (0, 500)
    values = evening.store.read(OWNER, lambda tx: tx.run_values(run["id"]))
    assert "could not be read from Upstox today" in json.dumps(values, default=str)


def test_previous_closes_that_moved_on_by_the_evening_cost_no_share_its_days(evening):
    """At 16:05 Upstox may already call today's close the previous one: every share that moved
    would read as split, tonight and in what is kept of it."""
    said = spiking(evening.keys)
    for item in said["data"].values():
        item["prev_close_price"] = item["last_price"]
    evening.source.closes._ask = Upstox(said)
    (run,) = asyncio.run(tick(evening))
    assert (run["matched"], run["not_checked"]) == (50, 1)
    assert evening.source.past().notes == {}
    member = evening.source.members(NIFTY500)[0]
    assert evening.source.prices(member) == (10_250, 9_900), "the change of the day is right too"


def test_one_share_that_split_is_not_judged_on_its_earlier_days(evening):
    said = spiking(evening.keys)
    said["data"]["NSE_EQ:10"]["prev_close_price"] = 49.5
    evening.source.closes._ask = Upstox(said)
    (run,) = asyncio.run(tick(evening))
    assert (run["matched"], run["not_checked"]) == (49, 2)
    assert set(evening.source.past().notes) == {evening.keys[10]}


def test_a_share_a_screen_follows_is_judged_on_its_ticks(evening):
    evening.source._universes["fno_stocks"] = evening.source.members(NIFTY500)[:1]
    evening.source._listed.pop(evening.keys[0])
    upstox = Upstox()
    evening.source.closes._ask = upstox
    asyncio.run(tick(evening))
    assert evening.keys[0] not in upstox.asked[0] and len(upstox.asked[0]) == 499


def test_the_universe_module_still_reads_the_releases_own_lists(world):
    assert world.lists.kept_names("NIFTY50") is None and len(universe.read_list("NIFTY50")) == 50
