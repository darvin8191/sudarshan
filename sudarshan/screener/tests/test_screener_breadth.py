"""M9.9: the F&O breadth. The count itself against hand-counted vectors (vectors/breadth.json), then
where it is read: a screen's line, the key limit at save, the page's op and its push, the replay
check, and what it costs the loop with every F&O stock and future of a day."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import date
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

import pytest
from screener_helpers import ms, want
from test_screener_feed_runtime import FakeFeed, health
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import (
    breadth,
    breadth_ops,
    chains,
    check,
    config,
    contract,
    runs,
    runtime,
    screen_ops,
    spec,
    words,
)
from sudarshan.screener import catalog as cat
from sudarshan.screener import store as store_module
from sudarshan.screener.bars import Bar, Bars, Sealed
from sudarshan.screener.ops import REGISTRY, ApiError
from sudarshan.screener.runs import Member
from sudarshan.screener.runtime import LiveSource
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.types import BREADTH_SHORT, Why

VECTORS = json.loads((Path(__file__).parent / "vectors" / "breadth.json").read_text("utf-8"))
CASES = VECTORS["cases"]
DAY, SESSION, MINUTE = "2026-10-28", 20261028, 60_000
AT = ms(DAY, "10:15")
RELIANCE, SBIN = "NSE_EQ|INE002A01018", "NSE_EQ|INE062A01020"
RELIANCE_FUT, SBIN_FUT = "NSE_FO|1", "NSE_FO|3"


def market(*pauses: Pause) -> Market:
    sessions = sessions_of(date(2026, 10, 28), trading_day=True)
    return Market(SESSION, sessions, 0, {}, Feed("connected", True, 0), tuple(pauses))


def bar(ago: int, price: int, oi: int = -1, vwap: int = 0) -> Bar:
    start = AT - (ago + 1) * MINUTE
    return Bar(start, price, price, price, price, 10, oi, vwap, 0, start + 50_000)


def counted(case: dict) -> breadth.Breadth:
    bars, frames, prev_oi = Bars(), {}, {}
    rows, stocks, futures = [], None, None
    if "stocks" in case:
        stocks = [SimpleNamespace(key=f"NSE_EQ|S{i}") for i in range(len(case["stocks"]))]
        for member, (price, vwap, close, ago) in zip(stocks, case["stocks"], strict=True):
            rows.append(Sealed(member.key, bar(ago, price, vwap=vwap), 10))
            frames[member.key] = {"cp": None if close is None else close / 100}
    if "futures" in case:
        futures = [SimpleNamespace(key=f"NSE_FO|F{i}") for i in range(len(case["futures"]))]
        for member, (price, close, oi, before, ago) in zip(futures, case["futures"], strict=True):
            rows.append(Sealed(member.key, bar(ago, price, oi), 10))
            frames[member.key] = {"cp": close / 100}
            if before is not None:
                prev_oi[member.key] = before
    bars.restore(SESSION, rows)
    return breadth.read(bars, market(), frames, AT, stocks=stocks, futures=futures, prev_oi=prev_oi)


# ---- the count ------------------------------------------------------------------------------------
@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_the_count_and_its_line(case):
    found = counted(case)
    expected = {
        what: want(raw) if isinstance(raw, dict) else breadth.Count(*raw)
        for what, raw in case["expect"].items()
    }
    assert dict(found.figures) == expected
    assert words.breadth_line(found, AT + 5000) == case["line"]
    for what, figure in expected.items():
        share = found.share(what)
        assert share == (figure if isinstance(figure, Why) else Fraction(100 * figure.n, figure.of))
    assert found.share("nothing") == Why(BREADTH_SHORT, (0, 0)), "nobody follows it"


def test_the_minimums_are_the_build_up_boards():
    board = json.loads((Path(__file__).parent / "vectors" / "buildup.json").read_text("utf-8"))
    assert cat.BOARD_MIN_PRICE == Fraction(board["defaults"]["min_price"])
    assert cat.BOARD_MIN_OI == Fraction(board["defaults"]["min_oi"])


def test_a_pause_over_the_last_trades_leaves_no_breadth():
    bars = Bars()
    stocks = [SimpleNamespace(key=f"NSE_EQ|S{i}") for i in range(3)]
    bars.restore(SESSION, [Sealed(m.key, bar(1, 101, vwap=100), 10) for m in stocks])
    read = lambda m: breadth.read(bars, m, {}, AT, stocks=stocks, futures=None, prev_oi={})  # noqa: E731
    assert read(market()).share("above_vwap") == 100
    paused = market(Pause(AT - 60_000, AT - 30_000, "feed"))
    assert read(paused).share("above_vwap") == Why(BREADTH_SHORT, (0, 3))


def test_the_page_reads_it_at_the_last_sealed_minute_of_the_cash_session():
    session = market().sessions["NSE_EQ"]
    read = lambda clock: breadth.moment_of(session, ms(DAY, clock))  # noqa: E731
    assert read("09:15:59") is None and read("09:16:04") is None, "its first minute is not sealed"
    assert read("09:16:05") == ms(DAY, "09:16")
    assert read("10:15:04") == ms(DAY, "10:14") and read("10:15:05") == ms(DAY, "10:15")
    assert read("20:00") == ms(DAY, "15:30") and breadth.moment_of(None, AT) is None


def test_a_check_after_the_cash_close_reads_the_market_as_it_closed():
    bars = Bars()
    stocks = [SimpleNamespace(key="NSE_EQ|S0")]
    end = market().sessions["NSE_EQ"].end
    last = Bar(end - MINUTE, 101, 101, 101, 101, 10, -1, 100, 0, end - 5000)
    bars.restore(SESSION, [Sealed("NSE_EQ|S0", last, 10)])
    late = breadth.read(
        bars, market(), {}, ms(DAY, "15:40"), stocks=stocks, futures=None, prev_oi={}
    )
    assert late.at == end and late.share("above_vwap") == 100


# ---- a screen --------------------------------------------------------------------------------------
def screen(what: str, universe: dict, op: str = "gte", num: str = "50") -> dict:
    return spec.check(
        {
            "name": "Breadth",
            "universe": universe,
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": {"breadth": what}, "op": op,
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
    """RELIANCE above its VWAP and yesterday's close, SBIN below both; both futures' prices up,
    open interest up on RELIANCE's and down on SBIN's."""
    rows = [
        (RELIANCE, {"ltp": 1410.0, "atp": 1405.0, "cp": 1400.0}),
        (SBIN, {"ltp": 790.0, "atp": 795.0, "cp": 800.0}),
        (RELIANCE_FUT, {"ltp": 1412.0, "cp": 1400.0, "oi": 1_100_000}),
        (SBIN_FUT, {"ltp": 806.0, "cp": 800.0, "oi": 900_000}),
    ]
    return [(k, {"key": k, "ltt": at, "ltq": 1, "ts_recv": at, **b}) for k, b in rows]


def drive(store, source, clock, stored: dict, until: str) -> None:
    store.write(OWNER, lambda tx: tx.screen_insert("B", stored, "active", ms(DAY, "09:00")))
    store.write(OWNER, lambda tx: tx.daily_put("oi_daily", [
        {"key": RELIANCE_FUT, "session": 20261027, "oi": 1_000_000},
        {"key": SBIN_FUT, "session": 20261027, "oi": 1_000_000},
    ]))  # fmt: skip
    source.new_day(clock["now"])
    asyncio.run(source.read_record())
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


def judged(source, stored: dict, boundary: int) -> dict[str, object]:
    plan = spec.compile_plan(stored)
    ctx = source.context(boundary, source.market.today)
    members = source.members(stored["universe"])
    return {j.member.symbol: j.outcome for j in asyncio.run(runs.evaluate(plan, members, source, ctx))}  # fmt: skip


def test_a_screen_on_the_fno_stocks_reads_the_breadth_and_follows_nothing_more(world):
    store, source, clock = world
    stored = screen("above_vwap", {"kind": "fno_stocks"})
    drive(store, source, clock, stored, "09:31:05")
    assert source.keys == {RELIANCE, SBIN}
    found = judged(source, stored, ms(DAY, "09:30"))
    assert {s: o.values["c1"]["l"] for s, o in found.items()} == {"RELIANCE": "50", "SBIN": "50"}
    assert screen_ops.values_text(stored, found["SBIN"].values) == "F&O stocks above VWAP 50%"


def test_a_build_up_breadth_follows_every_nearest_future_and_the_limit_counts_them(world):
    store, source, clock = world
    stored = screen("long_buildup", {"kind": "fno_stocks"})
    needs = chains.needs(spec.compile_plan(stored), stored["universe"])
    assert needs == [{"kind": "fno_futures"}]
    drive(store, source, clock, stored, "09:31:05")
    assert source.keys == {RELIANCE, SBIN, RELIANCE_FUT, SBIN_FUT}
    found = judged(source, stored, ms(DAY, "09:30"))
    assert found["SBIN"].values["c1"]["l"] == "50", "RELIANCE's future alone is a long build-up"
    # at save: two shares and two futures against a limit of three, both numbers said
    ctx = SimpleNamespace(
        parts={"source": source}, store=store, settings=SimpleNamespace(max_keys=3)
    )
    store.write(OWNER, lambda tx: tx.screen_remove(1))
    assert asyncio.run(screen_ops.over_keys(ctx, stored, None)) == (4, 3)
    with pytest.raises(ApiError) as refused:
        asyncio.run(screen_ops._within_keys(ctx, stored, None))
    assert "would follow 4 instruments tick by tick, 1 over its limit of 3" in refused.value.message


def test_the_replay_check_counts_the_same():
    ticks, at = [], ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:31:05"):
        ticks += [(key, at, body) for key, body in frames_at(at)]
        at += 30_000
    universes = {
        "fno_stocks": [Member(RELIANCE, "RELIANCE", "NSE", "NSE_EQ"), Member(SBIN, "SBIN", "NSE", "NSE_EQ")],
        "fno_futures": [Member(RELIANCE_FUT, "RELIANCE30OCT26FUT", "NFO", "NSE_FO"),
                        Member(SBIN_FUT, "SBIN30OCT26FUT", "NFO", "NSE_FO")],
    }  # fmt: skip
    row = lambda n, what: {"id": n, "version": 1, "name": what, "status": "active",  # noqa: E731
                           "spec": screen(what, {"kind": "fno_stocks"}), "updated_at": ms(DAY, "09:00")}  # fmt: skip
    lines = asyncio.run(
        check.replay_day(
            ticks,
            [row(1, "above_vwap"), row(2, "short_buildup")],
            universes,
            Calendar(),
            day=date(2026, 10, 28),
            stored={"prev_oi": {RELIANCE_FUT: 1_000_000, SBIN_FUT: 1_000_000}},
        )  # fmt: skip
    )
    at_930 = {line.screen: line.matched for line in lines if line.at == ms(DAY, "09:30")}
    assert at_930 == {"above_vwap": 2, "short_buildup": 0}


# ---- the page's line --------------------------------------------------------------------------------
class Pushes:
    """A store that keeps what the job queued."""

    def __init__(self):
        self.sent: list[dict] = []

    async def awrite(self, who, fn):
        fn(
            SimpleNamespace(
                outbox_add=lambda kind, ref, body, now, coalesce: self.sent.append(body)
            )
        )


def test_the_op_answers_the_line_and_its_figures(world):
    store, source, clock = world
    ctx = SimpleNamespace(parts={}, clock=lambda: clock["now"])
    nothing = {"at": None, "line": None, "figures": []}
    assert asyncio.run(REGISTRY["breadth"](ctx, {})) == nothing, "no price source yet"
    ctx.parts["source"] = source
    assert asyncio.run(REGISTRY["breadth"](ctx, {})) == nothing, "before the open"
    drive(store, source, clock, screen("above_vwap", {"kind": "fno_stocks"}), "09:31:31")
    got = asyncio.run(REGISTRY["breadth"](ctx, {}))
    assert got["at"] == ms(DAY, "09:31")
    assert got["line"] == "F&O breadth at 09:31: 1 of 2 above VWAP, 1 above yesterday's close"
    assert got["figures"][0] == {
        "what": "above_vwap", "label": "F&O stocks above VWAP", "n": 1, "of": 2, "total": 2,
        "pct": "50.00",
    }  # fmt: skip
    assert [f["what"] for f in got["figures"]] == ["above_vwap", "above_close"], (
        "no screen follows the futures, so the build-ups are not there"
    )


def test_the_push_goes_once_a_minute_and_only_when_it_says_something_new(world):
    store, source, clock = world
    drive(store, source, clock, screen("above_vwap", {"kind": "fno_stocks"}), "09:31:31")
    pushes = Pushes()
    service = SimpleNamespace(parts={"source": source}, clock=lambda: clock["now"], store=pushes)

    async def looks():
        last = await breadth_ops.tick(service, None)
        last = await breadth_ops.tick(service, last)
        clock["now"] += 3000
        await breadth_ops.tick(service, last)

    asyncio.run(looks())
    assert len(pushes.sent) == 1, "one push a minute"
    assert pushes.sent[0]["_event"] == contract.EVENT_BREADTH in contract.PUSH_EVENTS
    assert pushes.sent[0]["line"].startswith("F&O breadth at 09:31: 1 of 2 above VWAP")
    # after the closing prints nothing is looked at any more
    clock["now"] = ms(DAY, "16:30")
    assert asyncio.run(breadth_ops.tick(service, None)) is None and len(pushes.sent) == 1


def test_nothing_is_pushed_while_no_screen_follows_the_fno_stocks(world):
    store, source, clock = world
    source.new_day(clock["now"])
    clock["now"] = ms(DAY, "10:15:06")
    pushes = Pushes()
    service = SimpleNamespace(parts={"source": source}, clock=lambda: clock["now"], store=pushes)
    minute, sent = asyncio.run(breadth_ops.tick(service, None))
    assert sent is None and pushes.sent == [] and source.keys == frozenset()


# ---- what it costs ------------------------------------------------------------------------------------
def test_every_fno_stock_and_future_at_the_close_holds_the_loop_a_few_milliseconds():
    """210 shares and 210 futures with a bar for every minute of the day, at the last one: the
    screener's loop is never held over 50 ms (the best of three, on whatever machine this runs)."""
    names = [f"NSE_EQ|S{i}" for i in range(210)], [f"NSE_FO|F{i}" for i in range(210)]
    start, bars, rows = ms(DAY, "09:15"), Bars(), []
    for key in (*names[0], *names[1]):
        for m in range(375):
            at = start + m * MINUTE
            rows.append(Sealed(key, Bar(at, 100, 100, 100, 101, 1, 500 + m, 100, 0, at + 1000), m))
    bars.restore(SESSION, rows)
    frames = {key: {"cp": 1.0} for key in (*names[0], *names[1])}
    stocks, futures = ([SimpleNamespace(key=k) for k in each] for each in names)
    prev = dict.fromkeys(names[1], 500)
    took = []
    for _ in range(3):
        began = time.perf_counter()
        found = breadth.read(bars, market(), frames, ms(DAY, "15:30"), stocks=stocks,
                             futures=futures, prev_oi=prev)  # fmt: skip
        took.append(time.perf_counter() - began)
    assert found.figures["above_vwap"] == breadth.Count(210, 210, 210)
    assert min(took) < 0.05, f"{min(took) * 1000:.0f} ms"
