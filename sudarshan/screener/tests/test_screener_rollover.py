"""M9.9: the rollover, how much of an underlying's open interest is already in next month's future.
The two futures a line needs followed and counted, the figure from the day's minutes, the last week
it is counted in, and each reason it is "Not checked" for."""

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

from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import catalog as cat
from sudarshan.screener import (
    chains,
    check,
    config,
    rollover,
    runs,
    runtime,
    screen_ops,
    spec,
    words,
)
from sudarshan.screener import store as store_module
from sudarshan.screener.bars import Bar, Bars, Sealed
from sudarshan.screener.ops import ApiError
from sudarshan.screener.runs import Member
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.types import NO_DATA, NO_EVENTS, OVER_LIMIT, PAUSED, ROLLOVER, Why

DAY, SESSION, MINUTE = "2026-10-28", 20261028, 60_000
AT = ms(DAY, "10:15")
RELIANCE, SBIN = "NSE_EQ|INE002A01018", "NSE_EQ|INE062A01020"
NEAR, NEXT, SBIN_FUT = "NSE_FO|1", "NSE_FO|2", "NSE_FO|3"
DAYS = (20261028, 20261029, 20261030, 20261102, 20261103, 20261104, 20261105)
MONTHS = [(20261030, NEAR), (20261126, NEXT)]


def market(*pauses: Pause) -> Market:
    sessions = sessions_of(date(2026, 10, 28), trading_day=True)
    return Market(SESSION, sessions, 0, {}, Feed("connected", True, 0), tuple(pauses))


def bars_of(*rows: tuple[str, int, int]) -> Bars:
    """(key, minutes before 10:15 its bar ended, open interest)."""
    out = Bars()
    out.restore(
        SESSION,
        [
            Sealed(k, Bar(s := AT - (ago + 1) * MINUTE, 100, 100, 100, 100, 1, oi, 0, 0, s + 50_000), 1)
            for k, ago, oi in rows
        ],
    )  # fmt: skip
    return out


def answer(bars: Bars, *pauses: Pause, months=MONTHS, frames=None, prev=None, days=DAYS, **kw):
    return rollover.answer(
        months, AT, bars=bars, market=market(*pauses), frames=frames or {}, prev_oi=prev or {},
        days=days, **kw,
    )  # fmt: skip


# ---- the figure ------------------------------------------------------------------------------------
def test_it_is_next_months_share_of_both_at_the_runs_close():
    bars = bars_of((NEAR, 0, 700), (NEXT, 0, 300))
    assert answer(bars) == 30
    # a contract that has not traded for a while has not moved since
    assert answer(bars_of((NEAR, 0, 700), (NEXT, 40, 300))) == 30
    # a trade after the close judged is not read
    later = bars_of((NEAR, 0, 700), (NEXT, 5, 300), (NEXT, -3, 900))
    assert answer(later) == 30


def test_a_contract_that_has_not_traded_today_is_as_the_feed_says():
    bars = bars_of((NEAR, 0, 600))
    assert answer(bars, frames={NEXT: {"oi": 200}}) == 25
    assert answer(bars) == Why(NO_DATA, ("oi",)), "nothing heard of it"
    assert answer(bars, frames={NEXT: {"oi": 0}}) == Why(NO_DATA, ("oi",)), "0 is not sent"
    # it first traded after the moment asked (a late run): then it stood as it closed yesterday
    late = bars_of((NEAR, 0, 600), (NEXT, -3, 900))
    assert answer(late, prev={NEXT: 200}, frames={NEXT: {"oi": 900}}) == 25
    assert answer(late, frames={NEXT: {"oi": 900}}) == Why(NO_DATA, ("oi",))


def test_a_pause_after_its_last_trade_is_said():
    bars = bars_of((NEAR, 0, 700), (NEXT, 10, 300))
    pause = Pause(AT - 5 * MINUTE, AT - 4 * MINUTE, "feed")
    assert answer(bars, pause) == Why(PAUSED, (AT - MINUTE,))


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (20261030, 30),  # the expiry day itself
        (20261023, 30),  # five sessions before it (26, 27, 28, 29 and 30 Oct)
        (20261022, Why(ROLLOVER, ("far", 6))),
        (20261005, Why(ROLLOVER, ("far", 19))),
    ],
)
def test_it_is_counted_in_the_last_week_before_the_monthly_expiry(day, expected):
    calendar = Calendar()
    first = date(day // 10000, day // 100 % 100, day % 100)
    from sudarshan.screener.events import ahead

    found = answer(
        bars_of((NEAR, 0, 700), (NEXT, 0, 300)), days=ahead(first, calendar.is_trading_day, 60)
    )
    assert found == expected and cat.ROLL_SESSIONS == 5


def test_every_other_reason_it_is_not_known():
    bars = bars_of((NEAR, 0, 700), (NEXT, 0, 300))
    assert answer(bars, months=MONTHS[:1]) == Why(ROLLOVER, ("months", 0))
    assert answer(bars, months=()) == Why(ROLLOVER, ("months", 0))
    assert answer(bars, days=()) == Why(NO_EVENTS, ("calendar",))
    assert answer(bars, over=frozenset({NEXT}), limit=320) == Why(OVER_LIMIT, (320,))


# ---- what a line follows ----------------------------------------------------------------------------
def screen(universe: dict, num: str = "20", name: str = "Rolling") -> dict:
    return spec.check(
        {
            "name": name,
            "universe": universe,
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": {"oi": "rollover"}, "op": "gte",
                               "right": {"num": num}}]},
            "target": None,
        }
    )  # fmt: skip


@pytest.fixture
def world(tmp_path, master_fixture):  # noqa: F811
    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    clock = {"now": ms(DAY, "09:14:00")}
    source = LiveSource(
        store, FakeFeed(), master_fixture, settings, lambda: clock["now"], Calendar()
    )
    yield store, source, clock
    store.close()
    store_module.stop()


def frames_at(at: int) -> list[tuple[str, dict]]:
    rows = [
        (RELIANCE, {"ltp": 1410.0, "atp": 1405.0, "cp": 1400.0}),
        (SBIN, {"ltp": 790.0, "atp": 795.0, "cp": 800.0}),
        (NEAR, {"ltp": 1412.0, "cp": 1400.0, "oi": 700_000}),
        (NEXT, {"ltp": 1420.0, "cp": 1408.0, "oi": 300_000}),
        (SBIN_FUT, {"ltp": 806.0, "cp": 800.0, "oi": 900_000}),
    ]
    return [(k, {"key": k, "ltt": at, "ltq": 1, "ts_recv": at, **b}) for k, b in rows]


def drive(store, source, clock, stored: dict, until: str = "09:31:01") -> None:
    store.write(OWNER, lambda tx: tx.screen_insert("R", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    source.refresh_universes(runtime._active_universes(store), clock["now"])
    at = ms(DAY, "09:15:01")
    while at <= ms(DAY, until):
        source.on_frame(HEALTH, health(at), at)
        for key, body in frames_at(at):
            if key in source.keys:
                source.on_frame(key, json.dumps(body).encode(), at)
        clock["now"] = at
        source.persist(source.on_clock(at))
        at += 30_000


def judged(source, stored: dict) -> dict[str, object]:
    at = ms(DAY, "09:30")
    found = runs.evaluate(
        spec.compile_plan(stored), source.members(stored["universe"]), source,
        source.context(at, source.market.today),
    )  # fmt: skip
    return {j.member.symbol: j.outcome for j in asyncio.run(found)}


@pytest.mark.parametrize("kind", ["fno_futures", "fno_stocks"])
def test_a_line_follows_both_months_and_reads_them(world, kind):
    store, source, clock = world
    stored = screen({"kind": kind})
    assert chains.needs(spec.compile_plan(stored), stored["universe"]) == [
        {"kind": "roll", "id": kind}
    ]
    drive(store, source, clock, stored)
    shares = {RELIANCE, SBIN} if kind == "fno_stocks" else set()
    assert source.keys == {NEAR, NEXT, SBIN_FUT} | shares
    found = judged(source, stored)
    row = "RELIANCE" if kind == "fno_stocks" else "RELIANCE30OCT26FUT"
    assert found[row].kind == "hit" and found[row].values["c1"]["l"] == "30"
    assert screen_ops.values_text(stored, found[row].values) == "Rollover 30%"
    other = found["SBIN" if kind == "fno_stocks" else "SBIN30OCT26FUT"]
    assert other.kind == "not_checked" and other.why == (Why(ROLLOVER, ("months", 0)),)


def test_a_screen_that_would_not_fit_is_refused_with_both_numbers(world):
    """Two shares, their two nearest futures and one of the next month against a limit of four."""
    store, source, clock = world
    source.new_day(clock["now"])
    ctx = SimpleNamespace(
        parts={"source": source}, store=store, settings=SimpleNamespace(max_keys=4)
    )
    stored = screen({"kind": "fno_stocks"})
    with pytest.raises(ApiError) as refused:
        asyncio.run(screen_ops._within_keys(ctx, stored, None))
    assert refused.value.message == (
        "With this screen the screener would follow 5 instruments tick by tick, 1 over its limit "
        "of 4. 3 of them are futures for its Rollover line. Pause another screen, or choose a "
        "smaller list for this one."
    )
    ctx.settings.max_keys = 5
    asyncio.run(screen_ops._within_keys(ctx, stored, None))  # it fits
    # an Active one that adds the line is counted too: its universe stays, its needs move
    store.write(OWNER, lambda tx: tx.screen_insert("R", stored, "active", ms(DAY, "09:00")))
    source.refresh_universes(runtime._active_universes(store), clock["now"])
    assert asyncio.run(source.keys_with(runtime._active_universes(store))) == 5 == len(source.keys)


def test_a_watchlist_read_again_moves_its_futures_too(world):
    store, source, clock = world
    stored = screen({"kind": "watchlist", "list_id": 7})
    store.write(OWNER, lambda tx: tx.screen_insert("W", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    specs = runtime._active_universes(store)
    item = lambda symbol: {"symbol": symbol, "exchange": "NSE"}  # noqa: E731
    source.refresh_universes(specs, clock["now"], lists={7: [item("SBIN")]})
    assert source.keys == {SBIN, SBIN_FUT}
    held = [item("SBIN"), item("RELIANCE")]
    source.lists_reader = lambda _specs: asyncio.sleep(0, {7: held})
    assert asyncio.run(source.fresh_members(stored["universe"], clock["now"] + 5000)) is True
    assert source.keys == {SBIN, SBIN_FUT, RELIANCE, NEAR, NEXT}


def test_a_list_that_could_not_be_read_leaves_the_line_unread_too(world):
    store, source, clock = world
    stored = screen({"kind": "watchlist", "list_id": 7})
    store.write(OWNER, lambda tx: tx.screen_insert("W", stored, "active", ms(DAY, "09:00")))
    source.new_day(clock["now"])
    source.refresh_universes(runtime._active_universes(store), clock["now"], lists={})
    assert source.keys == frozenset() and source.master_ready is True


# ---- the replay check -----------------------------------------------------------------------------------
def test_the_replay_reads_back_every_universe_a_line_can_ask_for():
    """The kinds the check loads from screener.db are the kinds ``chains.needs`` answers."""
    lines = [
        {"ind": "rs"}, {"opt": "pcr", "underlying": "NIFTY"}, {"opt": "vix_rank"},
        {"opt": "iv_rank", "underlying": "NIFTY"}, {"breadth": "above_vwap"},
        {"breadth": "long_buildup"}, {"oi": "rollover"},
    ]  # fmt: skip
    kinds = set()
    for left in lines:
        stored = {**screen({"kind": "fno_futures"}), "where": {"all": [
            {"id": "c1", "left": left, "op": "gt", "right": {"num": "1"}}]}}  # fmt: skip
        plan = spec.compile_plan(spec.check(stored))
        kinds |= {s["kind"] for s in chains.needs(plan, stored["universe"])}
    assert kinds == chains.LINE_KINDS


def test_the_replay_check_reads_the_same_futures():
    ticks, at = [], ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:31:05"):
        ticks += [(key, at, body) for key, body in frames_at(at)]
        at += 30_000
    near = Member(NEAR, "RELIANCE30OCT26FUT", "NFO", "NSE_FO")
    sbin = Member(SBIN_FUT, "SBIN30OCT26FUT", "NFO", "NSE_FO")
    universes = {
        "fno_futures": [near, sbin],
        "roll:fno_futures": [near, Member(NEXT, "RELIANCE26NOV26FUT", "NFO", "NSE_FO"), sbin],
    }
    row = {"id": 1, "version": 1, "name": "rolling", "status": "active",
           "spec": screen({"kind": "fno_futures"}), "updated_at": ms(DAY, "09:00")}  # fmt: skip
    lines = asyncio.run(
        check.replay_day(ticks, [row], universes, Calendar(), day=date(2026, 10, 28))
    )
    found = {line.at: (line.matched, line.not_checked) for line in lines}
    assert found[ms(DAY, "09:30")] == (1, 1), "RELIANCE at 30%, SBIN with one month listed"


# ---- on the phone -----------------------------------------------------------------------------------------
def test_what_the_phone_says_of_it():
    about = cat.OI["rollover"].about
    assert "next month's, out of this month's and next month's together" in about
    assert f"last {cat.ROLL_SESSIONS} sessions before the monthly expiry" in about
    assert words.why_words(Why(ROLLOVER, ("far", 1))).endswith("expiry, 1 session away")
