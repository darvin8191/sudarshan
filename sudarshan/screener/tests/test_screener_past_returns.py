"""The sessions after an entry and NIFTY 50 beside every horizon (M9.20, D4): the hand-worked cases
(vectors/past_returns.json), the report, the level a run notes, the index followed for it, the
job's own measuring, and the op, with past days on and off."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import past_fakes as pf
import pytest
from past_fakes import FakeMaster, ms
from test_screener_forward_report import call, entry, make, service  # noqa: F401  (a fixture)
from test_screener_forward_store import (  # noqa: F401
    FakeSource,
    entries,
    judge_all,
    make_screen,
    opened,
)
from test_screener_past_figures import weekdays
from test_screener_runs import NOW, SESSION, due_for

from sudarshan.alerts.market.sessions import key_day
from sudarshan.screener import config, forward, forward_job, runner, runtime
from sudarshan.screener.bars import Bar
from sudarshan.screener.history import after
from sudarshan.screener.history.book import Book
from sudarshan.screener.history.days import Day
from sudarshan.screener.history.rows import OK, Read
from sudarshan.screener.runs import record
from sudarshan.screener.store import OWNER

VECTORS = json.loads((Path(__file__).parent / "vectors" / "past_returns.json").read_text("utf-8"))
KEY = "NSE_EQ|INE000A01010"


def days_of(rows) -> list[Day]:
    return [Day(s, c, c + 100, c - 100, c, 10) for s, c in rows]


def a_book(share=None, *, key=KEY, **read) -> Book:
    made = Book()
    made.on = True
    index = days_of(VECTORS["index"])
    made.put(Read(after.INDEX_KEY, "NIFTY", OK, complete_to=index[-1].session), index)
    if share is not None:
        given = {"complete_to": share[-1][0], **read}
        made.put(Read(key, "A", OK, **given), days_of(share))
    return made


def an_entry(given: dict, **extra) -> dict:
    fields = dict(given)
    kept = fields.pop("kept", None)
    exits = {"close": {"p": kept, "at": 0}} if kept is not None else None
    return {"id": 1, "key": KEY, "symbol": "A", "exchange": "NSE", "ran_at": 0, "exits": exits,
            "rule": "r", **fields, **extra}  # fmt: skip


@pytest.mark.parametrize("case", VECTORS["cases"], ids=[c["id"] for c in VECTORS["cases"]])
def test_the_sessions_after_an_entry(case):
    share = case.get("days", VECTORS["share"])
    book = a_book(share, **case.get("read", {}))
    given = an_entry(case["entry"])
    (found,) = after.with_sessions([given], book.held({KEY, after.INDEX_KEY}), 20261218)
    assert {key: found["exits"][key] for key in after.KEYS} == case["exits"]
    row = forward._row(found, after.KEYS)
    assert [row["moves"][key] for key in after.KEYS] == case["moves"]
    assert [row.get("index", {}).get(key) for key in after.KEYS] == case["index"]
    waiting = [k for k in after.KEYS if case["exits"][k].get("why") == "pending"]
    assert row["pending"] == waiting
    assert given == an_entry(case["entry"]), "the store's own row is not touched"


def test_without_the_indexs_days_every_session_is_still_to_come():
    book = Book()
    book.put(Read(KEY, "A", OK, complete_to=20261229), days_of(VECTORS["share"]))
    (found,) = after.with_sessions([an_entry(VECTORS["cases"][0]["entry"])], book.held([KEY]), 0)
    assert {found["exits"][key]["why"] for key in after.KEYS} == {"pending"}


# ---- the report --------------------------------------------------------------------------------
def report(found, tf="15", **kw):
    return forward.report(
        found, screen_id=7, rule="r", tf=tf, days=30, show_all=False, period_from=20261116,
        counting_since=20261101, now=ms(2026, 12, 30, 9, 0), **kw,
    )  # fmt: skip


def many(count: int, tf: str = "15") -> list[dict]:
    """Entries of Friday the 18th, a rupee apart in price, each measured by the day's end too."""
    made = [
        an_entry({"session": 20261218, "tf": tf, "price": 10_000 + n, "bench": 2_595_000,
                  "kept": 10_000}, id=count - n)
        for n in range(count)
    ]  # fmt: skip
    return after.with_sessions(made, a_book(VECTORS["share"]).held({KEY, after.INDEX_KEY}), 0)


def test_the_report_puts_the_sessions_beside_the_days_own_horizons():
    got = report(many(12), past_days=True)
    keys = [h["key"] for h in got["horizons"]]
    assert keys == ["1", "3", "5", "10", "close", "s1", "s2", "s3", "s5"]
    second = got["horizons"][6]
    assert (second["sessions"], second["minutes"], second["n"], second["rose"]) == (2, None, 12, 12)
    assert second["index"] == {"n": 12, "average": "0.96", "ahead": 12}
    third = got["horizons"][7]  # back at 100.00: only the entry at 100.00 is not under it
    assert (third["fell"], third["flat"]) == (11, 1)
    assert third["index"] == {"n": 12, "average": "0.19", "ahead": 0}
    assert third["missed"] == {"no_price": 0, "split": 0, "no_days": 0}
    assert "index" not in got["horizons"][4], "the day's close has no index level in this case"
    assert got["rows"][0]["index"]["s1"] == "0.58"
    assert got["words"]["sessions"] == forward.WORDS["sessions"]
    assert got["words"]["notes"] == [forward.WORDS["not_traded"]], "no word on the close: 15-min"
    assert got["words"]["line"].endswith("from the screener's own prices and the days' closes.")


def test_under_ten_the_index_is_counted_and_not_averaged():
    got = report(many(9), past_days=True)
    assert got["horizons"][6]["average"] is None
    assert got["horizons"][6]["index"] == {"n": 9, "average": None, "ahead": 9}


def test_a_screen_that_checks_after_the_close_has_the_sessions_alone():
    got = report(many(3, "after_close"), "after_close", past_days=True)
    assert [h["key"] for h in got["horizons"]] == list(after.KEYS)
    assert got["words"]["sample"] == "From 3 entries on 1 session, 18 Dec 2026."
    # v0.26.0 history review 5: the close its entries are measured from could not be bought
    assert got["words"]["notes"] == [
        "This screen checks after the close: its entries are measured from that day's closing "
        "price, which could no longer be bought by then.",
        "A share that did not trade on a day is taken at its last close before it; so is one that "
        "no longer trades under its old code after a split or a merger, which then shows no move. "
        "Dividends are not added back.",
    ]
    off = report(many(3, "after_close"), "after_close")
    assert off["words"]["sample"] == forward.WORDS["day_screen"] and "sessions" not in off["words"]
    assert "notes" not in off["words"], "past days off: nothing is measured over sessions"


# ---- the index inside the day --------------------------------------------------------------------
AT = ms(2026, 12, 18, 10, 30)


def bar(end: int, close: int) -> Bar:
    return Bar(end - 60_000, close, close, close, close, 0, -1, 0, 0, end - 1)


def test_the_index_stands_beside_the_days_own_exits():
    found = {"1": {"p": 10_100, "at": AT}, "3": {"p": 10_200, "at": AT + 1_800_000},
             "close": {"why": "paused"}}  # fmt: skip
    bars = [bar(AT - 60_000, 2_600_000), bar(AT, 2_601_000), bar(AT + 60_000, 2_700_000)]
    held = {"bench": 2_595_000}
    got = forward.with_index(held, found, bars)
    assert got["1"] == {"p": 10_100, "at": AT, "b": 2_601_000}, "the bar that ends there"
    assert "b" not in got["3"], "no bar of the index near half past ten: not known"
    assert got["close"] == {"why": "paused"}
    assert forward.with_index({"bench": None}, found, bars) is found
    assert forward.with_index(held, found, []) is found


def test_the_job_keeps_the_index_with_the_days_exits(opened):  # noqa: F811
    screen = make_screen(opened)
    judged = judge_all(screen, FakeSource({"NSE_EQ|A": 12_000}), 4)
    due = due_for(screen, 4)
    opened.write(OWNER, lambda tx: record(tx, tx.screen(screen["id"]), tx.state(screen["id"]), due,
                                          judged, NOW, bench=2_595_000))  # fmt: skip
    (kept,) = entries(opened, screen["id"])
    assert kept["bench"] == 2_595_000

    def rows(key, price):
        first = due.boundary.end - 60_000
        return [
            {"key": key, "start": first + n * 60_000, "o": price, "h": price, "l": price, "c": price,
             "v": 5, "oi": None, "atp": None, "src": "ticks", "flags": 0, "cum": None,
             "last_trade": first + n * 60_000 + 1} for n in range(20)
        ]  # fmt: skip

    opened.write(OWNER, lambda tx: tx.bars_put([*rows("NSE_EQ|A", 12_100),
                                                *rows(after.INDEX_KEY, 2_605_000)]))  # fmt: skip
    sessions = forward_job.sessions_on(pf_calendar(), key_day(SESSION))
    late = max(s.end for s in sessions.values()) + 3_600_000
    opened.write(OWNER, lambda tx: forward_job.measure(
        tx, tx.entries_open(session=SESSION), sessions, late))  # fmt: skip
    (kept,) = entries(opened, screen["id"])
    first = kept["exits"]["1"]
    assert (first["p"], first["b"]) == (12_100, 2_605_000)
    assert forward._index_move(kept, first) == Decimal("0.39")


def pf_calendar():
    return SimpleNamespace(is_trading_day=lambda day: day.weekday() < 5)


# ---- the level a run notes, and the index followed for it ----------------------------------------
@pytest.fixture
def live(tmp_path):
    from sudarshan.screener.store import ScreenerStore
    from sudarshan.screener.store import stop as stop_store

    class Feed:
        def follow(self, keys):
            self.topics = frozenset(keys)

    store = ScreenerStore(tmp_path / "screener.db")
    settings = config.Settings.from_env(
        {"SUDARSHAN_SCREENER": "on", "SUDARSHAN_SCREENER_MAX_KEYS": "2"}
    )
    clock = {"now": ms(2026, 12, 22, 9, 10)}
    source = runtime.LiveSource(store, Feed(), FakeMaster(stocks=4), settings, lambda: clock["now"],
                                pf.calendar_at(tmp_path))  # fmt: skip
    source.new_day(clock["now"])
    yield source, clock
    store.close()
    stop_store()


def test_the_index_is_followed_beside_the_limit_only_while_past_days_are_kept(live):
    source, clock = live
    screens = [{"kind": "fno_stocks"}]
    source.refresh_universes(screens, clock["now"], outside=source.outside_specs(clock["now"]))
    assert after.INDEX_KEY not in source.keys and len(source.keys) == 2
    source.past = lambda: Book()
    source.refresh_universes(
        screens, clock["now"], reuse=True, outside=source.outside_specs(clock["now"])
    )
    assert after.INDEX_KEY in source.keys and len(source.keys) == 3, "no share gives way for it"
    assert not source._record_open and not source.record_moved(clock["now"])
    assert after.INDEX_KEY not in {m.key for m in source.members({"kind": "fno_stocks"})}


def test_the_level_is_noted_while_the_index_ticks(live):
    source, clock = live
    now = clock["now"] = ms(2026, 12, 22, 10, 15, 5)
    source._last[after.INDEX_KEY], source._heard[after.INDEX_KEY] = {"ltp": 25_950.05}, now - 1_000
    assert source.bench_level(now) is None, "past days are off: nothing is noted"
    source.past = lambda: Book()
    assert source.bench_level(now) == 2_595_005
    assert source.bench_level(now + 180_000) is None, "a level three minutes old is not the level"
    source._last.clear()
    assert source.bench_level(now) is None


def test_the_runner_hands_the_level_to_the_record(monkeypatch):
    seen = {}

    def kept(tx, *args, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(
            run_key="k", status="done", matched=0, entered=0, exited=0, not_checked=0
        )

    class Store:
        def write(self, who, fn):
            return fn(SimpleNamespace(screen=lambda i: {}, state=lambda i: {}))

    screen = {"id": 1, "spec": {"universe": {"kind": "fno_stocks"}, "schema": 1, "name": "S",
                                "run": {"on": "close", "tf": 15},
                                "where": {"id": "c1", "left": {"field": "close", "tf": 15}, "op": "gt",
                                          "right": {"num": "1"}}}}  # fmt: skip
    due = due_for({"id": 1, "version": 1, "spec": screen["spec"]}, 4)
    monkeypatch.setattr(runner.runs, "record", kept)
    for level, expected in ((lambda now: 2_595_000, 2_595_000), (None, None)):
        source = FakeSource({})
        if level is not None:
            source.bench_level = level
        asyncio.run(runner.Runner(Store(), source, lambda: NOW, pf_calendar())._one(screen, due))
        assert seen["bench"] == expected


# ---- the op ----------------------------------------------------------------------------------------
def test_the_op_reads_the_sessions_from_memory(service):  # noqa: F811
    screen = make(service)
    sessions = weekdays(20261124, 60)
    book = Book()
    book.on = True
    for key, base in ((after.INDEX_KEY, 2_600_000), (KEY, 10_000)):
        book.put(Read(key, key, OK, complete_to=20261124),
                 [Day(s, base, base + 200, base - 200, base + n, 1) for n, s in enumerate(sessions)])  # fmt: skip
    service.store.write(OWNER, lambda tx: tx.entries_put([
        {**entry(screen, KEY, "2026-11-23", "10:15", 10_050), "bench": 2_600_000, "measured_at": 1,
         "exits": {"close": {"p": 10_058, "at": 0}}},
        {**entry(screen, "NSE_FO|1", "2026-11-23", "10:15", 500, run_id=2), "bench": None,
         "measured_at": 1, "exits": None},
    ]))  # fmt: skip
    off = call(service, id=screen["id"])
    assert [h["key"] for h in off["horizons"]] == list(forward.HORIZONS)
    service.parts["past"] = SimpleNamespace(book=book)
    on = call(service, id=screen["id"])
    first = next(h for h in on["horizons"] if h["key"] == "s1")
    assert (first["n"], first["pending"], first["missed"]["no_days"]) == (1, 0, 1)
    assert first["index"] == {"n": 1, "average": None, "ahead": 1}
    row = next(r for r in on["rows"] if r["symbol"] == "INE000A01010")
    assert row["moves"]["s1"] == "0.09" and row["index"]["s1"] == "0.00"
    assert row["pending"][-3:] == ["s2", "s3", "s5"], "tomorrow and after"
    book.on = False
    assert call(service, id=screen["id"]) == off, "switched off, the answer is as it was"
