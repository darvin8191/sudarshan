"""M9.14 (v0.26.0): checks every 2, 10, 20, 120 and 240 minutes beside the sizes there were, and
once a day at market open and at market close. Candles start at 09:15 whatever their size, the
day's last one is as short as the day leaves it and says so, and the After entry report measures
every size by its own candles or says why it never can."""

from __future__ import annotations

import asyncio
import random
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

import pytest
from screener_helpers import ms
from test_screener_runtime import Calendar

from sudarshan.alerts.market.clock import Feed, Market
from sudarshan.alerts.market.sessions import sessions_of
from sudarshan.screener import candles, check, dashboard, forward, presets, returns_ops, spec, words
from sudarshan.screener import scheduler as sch
from sudarshan.screener.bars import Bar, Bars, Sealed
from sudarshan.screener.engine import Context, Subject, judge
from sudarshan.screener.runs import Member
from sudarshan.screener.types import (
    DAY,
    MINUTE_TFS,
    NO_AUCTION,
    NOT_CHECKED,
    NOT_DUE,
    ONCE_A_DAY,
    Series,
    Why,
)

MINUTE = 60_000
#: Before 7 Dec 2026 futures and options trade to 15:40, and from it to 15:45.
OCTOBER, DECEMBER = date(2026, 10, 28), date(2026, 12, 8)
SESSIONS = {day: sessions_of(day, trading_day=True) for day in (OCTOBER, DECEMBER)}
SHARE, FUTURE = "NSE_EQ|INE002A01018", "NSE_FO|1"
#: Each size on a share's 375 minutes: how many candles, and the minutes of the last one.
CASH = {1: (375, 1), 2: (188, 1), 3: (125, 3), 5: (75, 5), 10: (38, 5), 15: (25, 15), 20: (19, 15),
        30: (13, 15), 60: (7, 15), 120: (4, 15), 240: (2, 135)}  # fmt: skip
#: The same on a future's 390 minutes from 7 Dec 2026.
FNO = {1: (390, 1), 2: (195, 2), 3: (130, 3), 5: (78, 5), 10: (39, 10), 15: (26, 15), 20: (20, 10),
       30: (13, 30), 60: (7, 30), 120: (4, 30), 240: (2, 150)}  # fmt: skip


def screen(on: str = "close", tf: int = 0, segments=("NSE_EQ",), since: int = 0) -> sch.Screen:
    return sch.Screen(1, 1, on, tf, frozenset(segments), since)


def at(day: date, text: str) -> int:
    return ms(day.isoformat(), text)


# ---- the candles of the day --------------------------------------------------------------------------
def test_the_tables_here_name_every_size():
    assert set(CASH) == set(FNO) == set(MINUTE_TFS)


@pytest.mark.parametrize("tf", MINUTE_TFS)
@pytest.mark.parametrize(("segment", "table"), [("NSE_EQ", CASH), ("NSE_FO", FNO)])
def test_the_checks_of_a_size_start_from_0915_and_end_with_the_session(tf, segment, table):
    grid = SESSIONS[DECEMBER][segment]
    found = sch.boundaries(screen("close", tf, [segment]), SESSIONS[DECEMBER])
    count, last = table[tf]
    assert len(found) == count
    assert [b.start for b in found] == [grid.start + k * tf * MINUTE for k in range(count)]
    assert all(b.end - b.start == tf * MINUTE for b in found[:-1])
    assert found[-1].end == grid.end and found[-1].end - found[-1].start == last * MINUTE
    assert all(b.at == b.end + sch.GRACE_MS and b.tf == str(tf) for b in found)
    assert [sch.short_of(b) for b in found[:-1]] == [None] * (count - 1)
    assert sch.short_of(found[-1]) == ((last, tf) if last < tf else None)


@pytest.mark.parametrize("tf", MINUTE_TFS)
@pytest.mark.parametrize("key", [SHARE, FUTURE])
def test_a_candle_is_its_own_minutes_whatever_the_size(tf, key):
    """Each candle at every check of the day against the minutes themselves."""
    rng = random.Random(tf)
    grid = SESSIONS[DECEMBER][key.partition("|")[0]]
    minutes, held = [], []
    for start in range(grid.start, grid.end, MINUTE):
        if rng.random() < 0.15:  # a minute without a trade makes no bar
            continue
        o, c = rng.randint(900, 1100), rng.randint(900, 1100)
        bar = Bar(start, o, max(o, c) + 3, min(o, c) - 3, c, rng.randint(1, 50), 7, 1000, 0, start)
        minutes.append(bar)
        held.append(Sealed(key, bar, 0))
    store = Bars()
    store.restore(20261208, held)
    market = Market(20261208, SESSIONS[DECEMBER], 0, {}, Feed("connected", True, 0))
    for boundary in sch.boundaries(screen("close", tf, [grid.segment]), SESSIONS[DECEMBER]):
        series = candles.read(store, key, tf, market, boundary.end)
        own = [b for b in minutes if boundary.start <= b.start < boundary.end]
        if not own:
            continue
        got = series.candle(len(series) - 1)
        assert (got.start, got.end) == (boundary.start, boundary.end) and not series.forming
        assert (got.o, got.h, got.low, got.c, got.v) == (
            own[0].o, max(b.h for b in own), min(b.low for b in own), own[-1].c, sum(b.v for b in own),
        )  # fmt: skip


def test_a_short_last_candle_is_said_on_its_check():
    """An hour that holds 15 minutes is no hour: the run says how much of one it had."""
    last = sch.boundaries(screen("close", 60), SESSIONS[OCTOBER])[-1]
    marks = words.run_marks(short=sch.short_of(last))
    assert words.mark_words(marks) == ("short last candle: 15 of 60 minutes",)
    whole = sch.boundaries(screen("close", 60), SESSIONS[OCTOBER])[0]
    assert words.run_marks(short=sch.short_of(whole)) == {}
    two = sch.boundaries(screen("close", 2), SESSIONS[OCTOBER])[-1]
    assert words.mark_words(words.run_marks(short=sch.short_of(two))) == (
        "short last candle: 1 of 2 minutes",
    )
    assert words.mark_words({"short": "nonsense"}) == ()


# ---- once a day: market open, market close ------------------------------------------------------------
def test_market_open_is_checked_once_at_the_close_of_the_first_minute():
    found = sch.boundaries(screen("market_open"), SESSIONS[OCTOBER])
    assert [(b.k, words.hm(b.start), words.hm(b.end), words.hms(b.at), b.tf) for b in found] == [
        (0, "09:15", "09:16", "09:16:05", "market_open")
    ]
    assert sch.short_of(found[0]) is None, "a minute is all it asks for"
    ask = lambda now, done=(): sch.due([screen("market_open")], SESSIONS[OCTOBER], at(OCTOBER, now),  # noqa: E731
                                       lambda key: key in done)  # fmt: skip
    assert ask("09:16:04") == []
    (due,) = ask("09:16:05")
    assert str(due.key) == "1:v1:20261028:market_open:0" and due.last and not due.late
    assert ask("09:20", {str(due.key)}) == [], "once a day"
    assert ask("09:20")[0].late is True, "a restart past it makes it late, and it says so"


@pytest.mark.parametrize(
    ("day", "segments", "closes", "latest"),
    [
        (OCTOBER, ("NSE_EQ",), "15:30", "15:30:05"),
        (OCTOBER, ("NSE_FO",), "15:40", "15:40:05"),
        (OCTOBER, ("NSE_EQ", "NSE_EQ+auction"), "15:30", "15:35:05"),
        (DECEMBER, ("NSE_FO",), "15:45", "15:45:05"),
        (DECEMBER, ("NSE_EQ", "NSE_EQ+auction"), "15:30", "15:45:05"),
        (DECEMBER, ("NSE_INDEX",), "15:30", "15:45:05"),
    ],
)
def test_market_close_is_the_finished_day_once_its_last_prices_are_in(
    day, segments, closes, latest
):
    one = screen("market_close", segments=segments)
    (found,) = sch.boundaries(one, SESSIONS[day])
    assert (words.hm(found.start), words.hm(found.end), found.tf) == (
        "09:15",
        closes,
        "market_close",
    )
    held = sch.Waits(printed=None, index="NSE_INDEX" in segments)
    made = lambda now, waits: sch.due([one], SESSIONS[day], at(day, now), lambda key: False,  # noqa: E731
                                      waits=lambda _s: waits)  # fmt: skip
    if latest[:5] == closes:  # nothing to wait for
        assert made(latest, held) and not made(f"{closes}:04", held)
        return
    assert not made(f"{closes}:05", held), "the closing prints, or the closing value, are still due"
    assert not made(latest[:-1] + "4", held)
    (due,) = made(latest, held)
    assert not due.late and due.last
    assert sch.next_at([one], SESSIONS[day], at(day, f"{closes}:30"), lambda _s: held) == at(
        day, latest
    )


def test_a_screen_made_during_the_day_checks_the_open_at_once_and_the_close_at_the_close():
    since = at(OCTOBER, "11:00")
    always = lambda key: False  # noqa: E731
    (first,) = sch.due([screen("market_open", since=since)], SESSIONS[OCTOBER], since, always)
    assert not first.late
    late = screen("market_close", since=since)
    assert sch.due([late], SESSIONS[OCTOBER], since, always) == []
    assert sch.next_at([late], SESSIONS[OCTOBER], since) == at(OCTOBER, "15:30:05")


def one_line(
    run: dict, left: dict, op: str = "gt", num: str = "0", kind: str = "fno_stocks"
) -> dict:
    return spec.check(
        {
            "name": "Once",
            "universe": {"kind": kind},
            "run": run,
            "where": {"all": [{"id": "c1", "left": left, "op": op, "right": {"num": num}}]},
            "target": None,
        }
    )


def series_of(tf, grid, *spans, forming: bool = False) -> Series:
    from sudarshan.screener.types import Candle

    rows = [Candle(s, e, grid.key, 100, 120, 90, 110, 500, 5, 105, 0) for s, e in spans]
    return Series.of(tf, rows, forming)


def test_the_open_judges_the_first_minute_and_leaves_out_what_did_not_trade_in_it():
    plan = spec.compile_plan(one_line({"on": "market_open"}, {"field": "close"}, "gt", "1"))
    grid = SESSIONS[OCTOBER]["NSE_EQ"]
    ctx = Context(grid.start + MINUTE, grid.key)
    traded = {1: series_of(1, grid, (grid.start, grid.start + MINUTE)),
              DAY: series_of(DAY, grid, (grid.start, grid.end), forming=True)}  # fmt: skip
    found = judge(plan, Subject("RELIANCE", traded), ctx)
    assert found.kind == "hit" and found.values["c1"]["l"] == "1.10"
    silent = {1: Series.of(1, []), DAY: Series.of(DAY, [])}
    assert judge(plan, Subject("SILENT", silent), ctx).kind == NOT_DUE


def test_the_close_judges_every_instrument_whose_day_is_over_and_waits_for_a_print():
    """A list with shares and futures in it is checked when the last of them closes: the share's
    day ended before that and is judged all the same."""
    stored = one_line({"on": "market_close"}, {"field": "close", "tf": 5}, "gt", "1")
    plan = spec.compile_plan(stored)
    cash, fno = SESSIONS[DECEMBER]["NSE_EQ"], SESSIONS[DECEMBER]["NSE_FO"]
    ctx = Context(fno.end, cash.key)
    day = {DAY: series_of(DAY, cash, (cash.start, cash.end)),
           5: series_of(5, cash, (cash.end - 5 * MINUTE, cash.end))}  # fmt: skip
    assert judge(plan, Subject("SBIN", day), ctx).kind == "hit"
    waiting = Subject("RELIANCE", day, auction_end=cash.end, printed=False)
    assert judge(plan, waiting, ctx).kind == NOT_CHECKED
    assert judge(plan, waiting, ctx).why == (Why(NO_AUCTION),)
    half = {DAY: series_of(DAY, cash, (cash.start, cash.end), forming=True), 5: day[5]}
    assert judge(plan, Subject("SBIN", half), Context(cash.end - MINUTE, cash.key)).kind == NOT_DUE


def test_a_line_that_reads_no_candle_is_due_after_the_close_too():
    """IV rank alone after the close was never due: nothing asked for the day's candle that says so."""
    from sudarshan.screener.engine import timeframes

    ready = presets.preset("iv_extremes")
    plan = spec.compile_plan(spec.check(ready.spec))
    assert plan.need == {} and timeframes(plan) == (DAY,)
    grid = SESSIONS[OCTOBER]["NSE_INDEX"]
    day = {DAY: series_of(DAY, grid, (grid.start, grid.end))}
    found = judge(plan, Subject("NIFTY", day, underlying="NIFTY"), Context(grid.end, grid.key))
    assert found.kind == NOT_CHECKED, "judged, and it says what is missing"


# ---- the words -------------------------------------------------------------------------------------------
def test_when_a_screen_checks_is_said_in_a_traders_words():
    assert dashboard.mode_of({"on": "close", "tf": 240}, False) == ("intraday", "240-min closes")
    said = {on: dashboard.mode_of({"on": on}, True) for on in ONCE_A_DAY}
    assert said == {
        "market_open": ("market_open", "At market open (09:16)"),
        "market_close": ("market_close", "At market close"),
        "after_close": ("after_close", "After the close (16:05)"),
    }
    now = at(OCTOBER, "11:00")
    line = lambda mode: words.card_line_words(  # noqa: E731
        "after_close", reason=None, engine_line="", run_at=at(OCTOBER, "09:16"), now=now,
        after_close="16:05", mode=mode,
    )  # fmt: skip
    assert line("market_open") == "Checks at market open (09:16) · matches as of 09:16"
    assert line("market_close") == "Checks at market close · matches as of 09:16"
    assert line("after_close") == "Checks after the close (16:05) · matches as of 09:16"
    where = [presets.where(one_line({"on": on}, {"field": "close"})) for on in ONCE_A_DAY]
    assert where == ["F&O stocks · at market open", "F&O stocks · at market close",
                     "F&O stocks · after the close"]  # fmt: skip


# ---- after entry ------------------------------------------------------------------------------------------------
def measured_by_hand(entry: dict, minutes: list[Bar], grid, size: int) -> dict[str, object]:
    """Each horizon from its words alone: the last trade by h whole candles after the check's."""
    out: dict[str, object] = {}
    for key, n in (("1", 1), ("3", 3), ("5", 5), ("10", 10), ("close", None)):
        end = grid.end if n is None else entry["candle_end"] + n * size * MINUTE
        if end > grid.end or entry["ran_at"] >= grid.end:
            out[key] = "after_close"
        else:
            out[key] = [b for b in minutes if b.end <= end][-1].c
    return out


@pytest.mark.parametrize("tf", MINUTE_TFS)
def test_the_after_entry_moves_are_right_for_every_size(tf):
    """Every check of the day of every size, each horizon worked out from the minutes by hand."""
    rng = random.Random(100 + tf)
    grid = SESSIONS[DECEMBER]["NSE_FO"]
    minutes = [Bar(s, 1000, 1010, 990, rng.randint(990, 1010), 5, 7, 1000, 0, s)
               for s in range(grid.start, grid.end, MINUTE)]  # fmt: skip
    seen = dict.fromkeys(forward.HORIZONS, 0)
    for boundary in sch.boundaries(screen("close", tf, ["NSE_FO"]), SESSIONS[DECEMBER]):
        entry = {"tf": str(tf), "price": 1000, "candle_end": boundary.end, "ran_at": boundary.at}
        found = forward.exits(entry, minutes, grid)
        got = {key: value.get("p", value.get("why")) for key, value in found.items()}
        assert got == measured_by_hand(entry, minutes, grid, tf), words.hm(boundary.end)
        for key, value in found.items():
            seen[key] += "p" in value
    never = {key for key, count in seen.items() if not count}
    assert never == {
        key for key in forward.HORIZONS
        if key != "close" and forward.out_of_day(key, forward.CANDLES[key] * tf)
    }, "a horizon is called out of reach exactly when no check of the day reaches it"  # fmt: skip


def report(tf: str, exits: dict, n: int = 12) -> dict:
    entries = [{"id": i, "rule": "r", "session": 20261208, "ran_at": 1, "symbol": f"S{i}",
                "exchange": "NSE", "price": 1000, "exits": exits} for i in range(n)]  # fmt: skip
    return forward.report(
        entries, screen_id=1, rule="r", tf=tf, days=30, show_all=False, period_from=20261101,
        counting_since=None, now=at(DECEMBER, "18:00"),
    )  # fmt: skip


def test_a_horizon_no_check_can_reach_says_so_in_place_of_a_bare_none():
    exits = {key: {"why": "after_close"} for key in forward.HORIZONS} | {
        "close": {"p": 1010, "at": 1}
    }
    found = {h["key"]: h for h in report("240", exits)["horizons"]}
    assert found["1"]["note"] == (
        "Never measured: the day is over before 1 candle of 240 minutes passes after a check."
    )
    assert found["3"]["note"] == (
        "Never measured: the day is over before 3 candles of 240 minutes pass after a check."
    )
    assert found["1"]["minutes"] == 240 and found["close"]["n"] == 12
    hour = {h["key"]: h["note"] for h in report("60", exits)["horizons"]}
    assert hour["5"] == "None measured." and hour["10"].startswith("Never measured: ")
    assert {h["note"] for h in report("15", exits)["horizons"][:4]} == {"None measured."}


def test_the_open_is_measured_in_minutes_and_the_close_waits_for_the_next_days():
    grid = SESSIONS[OCTOBER]["NSE_EQ"]
    minutes = [Bar(s, 1000, 1000, 1000, 1000 + (s - grid.start) // MINUTE, 5, -1, 0, 0, s)
               for s in range(grid.start, grid.end, MINUTE)]  # fmt: skip
    entry = {"tf": "market_open", "price": 1000, "candle_end": grid.start + MINUTE,
             "ran_at": grid.start + MINUTE + 5000}  # fmt: skip
    found = forward.exits(entry, minutes, grid)
    assert {key: value["p"] for key, value in found.items()} == {
        "1": 1001, "3": 1003, "5": 1005, "10": 1010, "close": 1374,
    }  # fmt: skip
    closing = {**entry, "tf": "market_close", "candle_end": grid.end, "ran_at": grid.end + 5000}
    assert {v["why"] for v in forward.exits(closing, minutes, grid).values()} == {"next_day"}
    assert [returns_ops._tf({"run": {"on": on}}) for on in ONCE_A_DAY] == list(ONCE_A_DAY)
    assert returns_ops._tf({"run": {"on": "close", "tf": 120}}) == "120"
    waits = {key: {"why": "next_day"} for key in forward.HORIZONS}
    for on, when in (("market_close", "at market close"), ("after_close", "after the close")):
        day = report(on, waits)
        assert day["words"]["sample"].startswith(f"This screen checks once a day, {when}.")
        assert day["tf"] == "after_close", "the page shows the sentence alone"
    opened = report("market_open", {})
    assert opened["tf"] == "1" and [h["minutes"] for h in opened["horizons"]] == [1, 3, 5, 10, None]


def test_a_move_is_rounded_as_it_always_was():
    assert forward.move(1000, 1005) == Decimal("0.50")
    third = Fraction(1, 3)
    assert forward.move(300, 301) == Decimal(float(third)).quantize(Decimal("0.01"), ROUND_HALF_UP)


# ---- a whole day through the pipeline ------------------------------------------------------------------------------
def test_a_day_is_checked_at_the_new_sizes_and_both_named_times():
    """One share that trades every minute: each screen's checks are its own candles, all of them
    judged on it, the short last one too."""
    open_at = at(OCTOBER, "09:15")
    ticks = [(SHARE, open_at + m * MINUTE + 1000,
              {"key": SHARE, "ltt": open_at + m * MINUTE + 1000, "ltq": 1, "ltp": 1400.0 + m % 7,
               "cp": 1390.0, "ts_recv": open_at + m * MINUTE + 1000}) for m in range(375)]  # fmt: skip
    runs = [{"on": "close", "tf": tf} for tf in (10, 20, 120, 240)] + [
        {"on": on} for on in ONCE_A_DAY
    ]
    screens = [
        {"id": i + 1, "version": 1, "name": str(run.get("tf", run["on"])), "status": "active",
         "spec": one_line(run, {"field": "close"}, "gt", "1"), "updated_at": at(OCTOBER, "08:00")}
        for i, run in enumerate(runs)
    ]  # fmt: skip
    member = Member(SHARE, "RELIANCE", "NSE", "NSE_EQ", False)
    lines = asyncio.run(
        check.replay_day(ticks, screens, {"fno_stocks": [member]}, Calendar(), day=OCTOBER)
    )
    by_screen: dict[str, list] = {}
    for line in lines:
        by_screen.setdefault(line.screen, []).append(line)
    assert {name: len(found) for name, found in by_screen.items()} == {
        "10": 38, "20": 19, "120": 4, "240": 2, **dict.fromkeys(ONCE_A_DAY, 1),
    }  # fmt: skip
    assert {line.matched for line in lines} == {1} and {line.not_checked for line in lines} == {0}
    assert [words.hm(by_screen[name][0].at) for name in ONCE_A_DAY] == ["09:16", "15:30", "15:30"]
    assert [words.hm(line.at) for line in by_screen["120"]] == ["11:15", "13:15", "15:15", "15:30"]
    assert [words.hm(line.at) for line in by_screen["240"]] == ["13:15", "15:30"]


def test_the_auctions_own_session_adds_no_check():
    """Before 7 Dec 2026 a stock that closes by auction traded to 15:15, and no candle of a share
    ends there but the ones that divide it: a 240-minute screen had a check with nothing in it."""
    cas = screen("close", 240, ["NSE_EQ", "NSE_EQ+auction"])
    for day in (OCTOBER, DECEMBER):
        ends = [words.hm(b.end) for b in sch.boundaries(cas, SESSIONS[day])]
        assert ends == ["13:15", "15:30"]
