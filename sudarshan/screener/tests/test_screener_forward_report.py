"""M9.20 GA7.8a: the After entry report and its op.

The hand-typed vectors (``vectors/forward_report.json``) go through the pure report: counts,
average, median and the middle half, the three sample bands and their words, the rule filter and
``all``, today's candles not closed yet. The op is held to its bounds (10, 30 or 100 sessions, the
1 s budget), to the screen's own entries of the period, to today's measured on the fly from the
store's bars, and to reading the store alone: no feed, no OpenAlgo, no network. It is also held
to leaving the service's loop free while it works, and to stopping once its budget is spent (M1
of the v0.18.0 review).
"""

from __future__ import annotations

import asyncio
import gc
import itertools
import json
import math
import os
import socket
import threading
import time
import warnings
from pathlib import Path
from typing import NamedTuple

import pytest
from loop_evidence import Evidence
from screener_helpers import ms
from sqlalchemy import insert
from test_screener_runtime import Calendar

from sudarshan.screener import forward, migrations, returns_ops, spec
from sudarshan.screener import store as store_module
from sudarshan.screener.contract import OPS
from sudarshan.screener.ops import REGISTRY, ApiError
from sudarshan.screener.returns_ops import WORDS, period_from
from sudarshan.screener.service import Service
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.screener.tests.test_screener_service import FERNET, settings_for
from sudarshan.tasks import cancel_and_wait

VECTORS = json.loads((Path(__file__).parent / "vectors" / "forward_report.json").read_text())
HORIZONS = ("1", "3", "5", "10", "close")


def _entries(raw) -> list[dict]:
    out = []
    for ident, session, at, price, rule, *exits in raw:
        day = f"{session // 10000}-{session // 100 % 100:02d}-{session % 100:02d}"
        out.append(
            {
                "id": ident, "session": session, "ran_at": ms(day, at), "price": price,
                "rule": rule, "symbol": VECTORS["symbol"], "exchange": VECTORS["exchange"],
                "exits": {
                    h: ({"p": e, "at": 0} if isinstance(e, int) else {"why": e})
                    for h, e in zip(HORIZONS, exits, strict=True)
                },
            }
        )  # fmt: skip
    return out


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda case: case["name"])
def test_the_report_vectors(case):
    got = forward.report(
        _entries(case["entries"]),
        screen_id=7,
        rule=case["rule"],
        tf=case["tf"],
        days=case["days"],
        show_all=case["all"],
        period_from=case["period_from"],
        counting_since=case["counting_since"],
        now=ms(*case["now"]),
    )
    out = case["out"]
    for name in ("from_session", "to_session", "sessions", "entries", "rule_since", "earlier"):
        assert got[name] == out[name], name
    assert (got["screen_id"], got["days"], got["all"], got["tf"]) == (
        7, case["days"], case["all"], case["tf"],
    )  # fmt: skip
    assert got["counting_since"] == case["counting_since"]
    assert got["horizons"] == out["horizons"]
    assert got["words"] == {
        "title": "How entries moved after they entered",
        "sample": out["sample"],
        "caution": forward.WORDS["caution"],
        "line": out["line"],
    }
    assert [row["entry_id"] for row in got["rows"]] == out["row_ids"]
    for want in out.get("rows", []):
        found = next(row for row in got["rows"] if row["entry_id"] == want["entry_id"])
        assert found == {**want, "at": ms(*want["at"])}


def test_the_words_never_claim_what_this_is_not():
    text = json.dumps([forward.WORDS, [case["out"]["sample"] for case in VECTORS["cases"]]]).lower()
    for word in ("profit", "win rate", "accuracy", "expected", " will ", "returns you made"):
        assert word not in text, word
    assert "backtest" in forward.WORDS["caution"].lower()
    assert forward.WORDS["caution"].startswith("Not a backtest")
    assert "real-time" not in text


def test_the_list_of_rows_stops_at_fifty_newest_first():
    raw = [[i, 20261125, "10:15:05", 10000, "r1", 10010, "late", "late", "late", "late"]
           for i in range(80, 0, -1)]  # fmt: skip
    got = forward.report(
        _entries(raw), screen_id=1, rule="r1", tf="15", days=30, show_all=False,
        period_from=20261020, counting_since=None, now=ms("2026-11-25", "16:00"),
    )  # fmt: skip
    assert [row["entry_id"] for row in got["rows"]] == list(range(80, 30, -1))
    assert got["entries"] == 80 and got["horizons"][0]["n"] == 80


# ---- the op ------------------------------------------------------------------------------------
DAY = "2026-11-25"
NOW = ms(DAY, "11:20")
SPEC = {
    "schema": 1,
    "name": "Above hundred",
    "universe": {"kind": "fno_stocks"},
    "run": {"on": "close", "tf": 15},
    "where": {
        "id": "c1",
        "left": {"field": "close", "tf": 15},
        "op": "gt",
        "right": {"num": "100"},
    },
    "target": None,
}


class Tripwire:
    """Any attribute read is a call the op must never make (the feed, OpenAlgo, the alerts)."""

    def __getattr__(self, name):
        raise AssertionError(f"the returns op reached outside the store: {name}")


@pytest.fixture
def service(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("the returns op opened a connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    svc = Service(settings_for(1, SUDARSHAN_SCREENER_STATE_DIR=str(tmp_path)), FERNET, jobs={})
    svc.store = ScreenerStore(tmp_path / "screener.db")
    svc.clock = lambda: NOW
    svc._calendar = Calendar()
    svc.parts = {"source": Tripwire(), "engine": Tripwire(), "link": Tripwire()}
    yield svc
    svc.store.close()
    store_module.stop()


def call(svc, **args):
    return asyncio.run(REGISTRY["returns"](svc, args))


def make(svc, raw=SPEC) -> dict:
    stored = spec.check(raw)
    return svc.store.write(OWNER, lambda tx: tx.screen_insert("S", stored, "active", NOW - 1))


def entry(screen: dict, key: str, day: str, end: str, price: int, rule=None, run_id=1) -> dict:
    session = int(day.replace("-", ""))
    return {
        "screen_id": screen["id"], "run_id": run_id, "session": session, "key": key,
        "symbol": key.rsplit("|", 1)[-1], "exchange": "NSE", "tf": "15",
        "candle_start": ms(day, end) - 900_000, "candle_end": ms(day, end),
        "ran_at": ms(day, end) + 5_000, "price": price,
        "rule": rule or forward.rule_of(screen["spec"]),
    }  # fmt: skip


def test_the_op_is_in_the_contract_with_its_query():
    found = next(o for o in OPS if o.name == "returns")
    assert (found.method, found.route, found.cls) == ("GET", "/screens/<id>/returns", "read")
    assert found.query == (("days", "int"), ("all", "flag"))


def test_the_period_is_10_30_or_100_sessions_and_30_when_none_is_named(service):
    screen = make(service)
    assert call(service, id=screen["id"])["days"] == 30
    for days in (10, 30, 100):
        assert call(service, id=screen["id"], days=days)["days"] == days
    for days in (7, 0, 31, "30", True):
        with pytest.raises(ApiError) as caught:
            call(service, id=screen["id"], days=days)
        assert (caught.value.code, caught.value.message) == (
            "bad_request", "Pick 10, 30 or 100 sessions.",
        )  # fmt: skip
    with pytest.raises(ApiError) as caught:
        call(service, id=screen["id"] + 9)
    assert caught.value.code == "not_found"


def test_the_period_counts_trading_sessions_and_never_passes_the_kept_runs():
    from datetime import date

    calendar = Calendar()  # weekdays trade
    assert period_from(calendar, date(2026, 11, 25), 10, 100) == 20261112
    assert period_from(calendar, date(2026, 11, 29), 1, 100) == 20261127, "a Sunday's period"
    assert period_from(calendar, date(2026, 11, 25), 100, 90) == 20260827


def test_the_op_answers_the_screens_entries_with_todays_measured_on_the_fly(service):
    screen = make(service)
    other = make(service)
    key = "NSE_EQ|INE000A01001"

    def fill(tx):
        tx.meta_set(migrations.ENTRIES_SINCE, str(ms("2026-11-20", "08:00")), NOW)
        measured = entry(screen, key, "2026-11-24", "10:15", 100000, run_id=1)
        tx.entries_put([measured])
        found = tx.entries_of(screen["id"], 0)[0]
        tx.entry_exits_put(
            found["id"],
            {"1": {"p": 101000, "at": 0}, "3": {"why": "late"}, "5": {"why": "late"},
             "10": {"why": "after_close"}, "close": {"p": 99000, "at": 0}},
            ms("2026-11-24", "16:15"),
        )  # fmt: skip
        tx.entries_put(
            [
                entry(screen, key, DAY, "10:15", 100000, run_id=2),  # today, not measured yet
                entry(screen, key, "2026-11-23", "10:15", 100000, rule="before", run_id=3),
                entry(other, key, DAY, "10:15", 100000, run_id=4),  # another screen's
                entry(screen, key, "2026-09-01", "10:15", 100000, run_id=5),  # before the period
            ]
        )
        tx.bars_put(
            [
                {"key": key, "start": ms(DAY, start), "o": c, "h": c, "l": c, "c": c, "v": 10,
                 "oi": None, "atp": None, "src": "ticks", "flags": 0, "cum": None,
                 "last_trade": ms(DAY, start) + 30_000}
                for start, c in (("10:14", 100000), ("10:29", 100500), ("10:59", 100800),
                                 ("11:19", 101000))
            ]
        )  # fmt: skip

    service.store.write(OWNER, fill)
    got = call(service, id=screen["id"])
    assert (got["entries"], got["earlier"], got["sessions"]) == (2, 1, 2)
    assert got["counting_since"] == 20261120 and got["rule_since"] == 20261124
    assert got["words"]["sample"] == (
        "From 2 entries since its conditions changed (24 Nov). Earlier: 1 more. Entries are kept "
        "from 20 Nov 2026."
    )
    assert (
        got["words"]["line"] == "Worked out at 11:20 on Wed 25 Nov from the screener's own prices."
    )
    today = got["rows"][0]
    assert today["session"] == 20261125 and today["price"] == 100000
    assert today["moves"]["1"] == "0.50" and today["moves"]["3"] == "0.80"
    assert today["pending"] == ["5", "10", "close"], "a candle not closed yet was measured"
    first = {h["key"]: h for h in got["horizons"]}
    assert (first["1"]["n"], first["1"]["rose"], first["5"]["pending"]) == (2, 2, 1)
    assert first["5"]["missed"]["late"] == 1 and first["3"]["minutes"] == 45
    nothing = service.store.read(OWNER, lambda tx: tx.entries_open(session=20261125))
    assert len(nothing) == 2, "the read wrote today's exits"

    shown = call(service, id=screen["id"], all=True)
    assert (shown["entries"], shown["earlier"], shown["all"]) == (3, 1, True)
    assert shown["words"]["sample"] == (
        "From 3 entries on 3 sessions, 23 Nov to 25 Nov 2026. Entries are kept from 20 Nov 2026."
    )


def test_the_op_says_try_again_past_its_one_second_budget(service):
    screen = make(service)
    ticks = iter([0.0, 1.5, 1.6])
    service.monotonic = lambda: next(ticks)
    with pytest.raises(ApiError) as caught:
        call(service, id=screen["id"])
    assert (caught.value.code, caught.value.message) == (
        "unavailable", "This took too long to work out. Try again in a minute.",
    )  # fmt: skip


def test_a_day_screen_answers_its_own_sentence(service):
    day_spec = {**SPEC, "run": {"on": "after_close"}}
    day_spec["where"] = {**SPEC["where"], "left": {"field": "close", "tf": "D"}}
    screen = make(service, day_spec)
    got = call(service, id=screen["id"])
    assert got["tf"] == "after_close"
    assert got["words"]["sample"].startswith("This screen checks once a day, after the close.")


# ---- a busy screen: the loop stays free, and the work stops at the budget (M1) ----------------------
LATE = ms(DAY, "15:00")
MINUTES = [
    f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(60) if (9, 15) <= (h, m) < (15, 30)
]
TOO_LONG = ("unavailable", WORDS["too_long"])
TOO_MANY = ("unavailable", WORDS["too_many"])


def busy(svc, n_entries: int, n_keys: int) -> dict:
    """A screen with ``n_entries`` of today's entries over ``n_keys`` instruments, each with a
    whole day of minute bars, read at 15:00: the review's busy screen."""
    svc.clock = lambda: LATE
    screen = make(svc)
    keys = [f"NSE_EQ|INE{i:09d}" for i in range(n_keys)]
    ends = [m for m in MINUTES if m[3:] in ("00", "15", "30", "45") and "09:15" < m < "14:45"]
    bars = [
        {"key": key, "start": ms(DAY, m), "o": 100000, "h": 100100, "l": 99900, "c": 100000 + j,
         "v": 10, "oi": None, "atp": None, "src": "ticks", "flags": 0, "cum": None,
         "last_trade": ms(DAY, m) + 30_000}
        for key in keys for j, m in enumerate(MINUTES)
    ]  # fmt: skip

    def fill(tx):
        tx.entries_put(
            entry(screen, keys[i % n_keys], DAY, ends[i % len(ends)], 100000 + i, run_id=i + 1)
            for i in range(n_entries)
        )
        tx.conn.execute(insert(tx._t("bar_today")), bars)  # bars_put row by row is far slower

    svc.store.write(OWNER, fill)
    return screen


def watch_exits(monkeypatch) -> list[str]:
    """The thread each entry's exits are worked out on, in order."""
    threads: list[str] = []
    exits = forward.exits

    def watched(*args, **kwargs):
        threads.append(threading.current_thread().name)
        return exits(*args, **kwargs)

    monkeypatch.setattr(forward, "exits", watched)
    return threads


#: The longest the loop may stand still, and a sealed bar's write may wait (seconds).
LIMIT = 0.05


class Window(NamedTuple):
    """One measured window: the longest the loop stood still and the longest a write waited, in
    seconds (``math.inf`` when no write got through), and what was seen beside them."""

    stood: float
    waited: float
    seen: Evidence | None = None


def window(service, screen: dict, entries: int, stall: float = 0.0) -> Window:
    """One measured window: the op on ``screen`` (``entries`` of today's entries) with a ticker
    and the feed's job beside it. The feed's job writes a sealed bar every 20 ms with a
    synchronous store write, as ``LiveSource.persist`` does, so a read that held the store thread
    long would stop the loop through it. ``stall`` makes the job's first write in the window take
    that long by itself, as a stall of the machine or of its disk would.

    A full garbage collection stops every thread, the loop's too, whatever the op does, so the
    window is measured with the collector off."""
    gaps: list[float] = []
    waits: list[float] = []
    last = [time.perf_counter()]
    pending = [0.0]
    seen = Evidence()

    def stood_still(gap: float) -> None:
        gaps.append(gap)
        seen.stood(gap)

    async def ticker():
        while True:
            await asyncio.sleep(0.005)
            stood_still(time.perf_counter() - last[0] - 0.005)
            last[0] = time.perf_counter()

    def put(row: dict, pause: float):
        def write(tx):
            tx.bars_put([row])
            if pause:
                time.sleep(pause)  # on the store thread, inside the write, as a slow sync would be

        return write

    async def feed():
        for n in range(1, 1_000_000):
            await asyncio.sleep(0.02)
            row = {"key": "NSE_EQ|INE999999999", "start": ms(DAY, "14:59"), "o": n, "h": n,
                   "l": n, "c": n, "v": 1, "oi": None, "atp": None, "src": "ticks", "flags": 0,
                   "cum": None, "last_trade": None}  # fmt: skip
            pause, pending[0] = pending[0], 0.0
            write = put(row, pause)
            seen.mark()
            began = time.perf_counter()
            service.store.write(OWNER, write)
            ended = time.perf_counter()
            waits.append(ended - began)
            seen.wrote(write, began, ended)

    async def main():
        tasks = [asyncio.create_task(ticker()), asyncio.create_task(feed())]
        try:
            await asyncio.sleep(0.05)
            gaps.clear()
            waits.clear()
            seen.clear()
            pending[0] = stall
            try:
                got = await REGISTRY["returns"](service, {"id": screen["id"]})
            except ApiError as exc:
                got = exc
            stood_still(time.perf_counter() - last[0])  # a loop that stood still shows here
            return got
        finally:
            await cancel_and_wait(*tasks)

    gc.disable()
    try:
        with seen.watching():
            got = asyncio.run(main())
    finally:
        gc.enable()
    if isinstance(got, ApiError):  # a slower box spends the budget first: it must say so
        assert (got.code, got.message) in (TOO_LONG, TOO_MANY)
    else:
        assert got["entries"] == entries
    return Window(max(gaps), max(waits, default=math.inf), seen)  # none: no write got through


def skip_if_loaded() -> None:
    """A box so loaded that wall time says nothing is skipped, and says so."""
    if os.getloadavg()[0] > 3 * (os.cpu_count() or 1):
        pytest.skip("the box is too loaded to time the loop; the structural tests still run")


def middle(windows: list[Window]) -> tuple[float, float]:
    """The middle of three windows' longest stand-still, and of their longest waits."""
    return sorted(w.stood for w in windows)[1], sorted(w.waited for w in windows)[1]


def in_ms(windows: list[Window]) -> str:
    """Each window's longest stand-still and longest wait, and on a line of its own what was seen
    in each window over the limit (``loop_evidence``), for a failure's message or the warning."""
    figures = "; ".join(
        f"stood {w.stood * 1000:.0f} ms, "
        + (f"waited {w.waited * 1000:.0f} ms" if w.waited < math.inf else "no write")
        for w in windows
    )
    return "\n".join([figures, *(
        f"window {n}: {w.seen.line()}" for n, w in enumerate(windows, 1)
        if w.seen is not None and max(w.stood, w.waited) >= LIMIT
    )])  # fmt: skip


def test_the_loop_stays_free_while_the_op_works_on_2000_entries(service):
    """A ticker and the feed's job run beside the op on 2,000 of today's entries over 320
    instruments (``window``). Before the fix the loop stood still for the whole op (0.4 s at 200
    entries, 1.5 s at 1,000 on the review's box).

    The op is measured in three windows and judged on the middle one. A stall of a shared build
    machine can land in any one window, whatever the op does: v0.25.0's release build failed on
    one of 156 ms, where twenty windows measured afterwards on the same kind of machine, ten of
    them inside the build's own run of every test, stood still 22 ms at most; what caused it is
    not known. A hold of the op's own that comes back in most windows still fails the middle one
    (the op from before the fix stood still about 1.5 s in every window), and so does one of 80
    ms on every slice (the test after next). One that shows in only one window of three passes,
    as a stall of the machine does: that is what this gives up, so a window over the limit is
    left in the run's log as a warning. On a box slower than the review's the 1 s budget ends
    the op first, and the window measures that second of its work.

    A window over the limit says what was seen beside it (v0.26.0, ``loop_evidence``): the
    write's wait against its run, each thread's CPU time and involuntary switches, and the box's
    steal and disk wait, so the next outlier names its cause.

    A box so loaded that wall time says nothing is skipped and says so; the structural tests
    below hold the work's threads and its stop either way."""
    skip_if_loaded()
    screen = busy(service, 2000, 320)
    windows = [window(service, screen, 2000) for _ in range(3)]
    stood, waited = middle(windows)
    assert stood < LIMIT, f"the loop stood still for {stood * 1000:.0f} ms: {in_ms(windows)}"
    assert waited < math.inf, "the feed's job never wrote while the op worked"
    assert waited < LIMIT, f"a sealed bar's write waited {waited * 1000:.0f} ms: {in_ms(windows)}"
    if max(max(w.stood, w.waited) for w in windows) >= LIMIT:
        warnings.warn(
            f"the loop-lag test passed on its middle window, one window was over 50 ms: "
            f"{in_ms(windows)}",
            stacklevel=1,
        )


#: The most the loop stood still, and a write waited, in the twenty windows measured on the
#: build's kind of machine after v0.25.0's release build failed.
QUIET = Window(0.022, 0.022)


def test_one_stall_of_the_machine_is_not_the_ops(service):
    """v0.25.0's release build: one stall of 156 ms in the one window this check then had, and
    the build failed. Here the feed's first write in one window takes 150 ms by itself, as a
    stall of the machine or of its disk would: that window stands still that long, so a check
    on one window fails on it. With two quiet windows (``QUIET``), in any order, the middle of
    three passes; with a second stalled window it fails. The quiet windows are figures, not
    measured here, so a stall of the machine during this test cannot fail it."""
    screen = busy(service, 600, 96)
    stalled = window(service, screen, 600, stall=0.15)
    assert stalled.stood >= 0.14 and stalled.waited >= 0.15, in_ms([stalled])
    for order in itertools.permutations([stalled, QUIET, QUIET]):
        assert max(middle(list(order))) < LIMIT, in_ms(list(order))
    assert min(middle([stalled, stalled, QUIET])) >= LIMIT, in_ms([stalled, stalled, QUIET])
    assert "window 1: the longest write waited" in in_ms([stalled, QUIET, QUIET])


def test_a_hold_of_the_ops_own_shows_in_every_window(service, monkeypatch):
    """The middle window still sees what the check is for. A read of the op's that holds the
    store thread 80 ms on every slice makes the feed's writes, and the loop through them, wait
    in every window, so the check fails on it."""
    sliced = returns_ops._slice

    def held(*args, **kwargs):
        time.sleep(0.08)
        return sliced(*args, **kwargs)

    monkeypatch.setattr(returns_ops, "_slice", held)
    screen = busy(service, 600, 96)
    windows = [window(service, screen, 600) for _ in range(3)]
    stood, waited = middle(windows)
    assert stood >= LIMIT and waited >= LIMIT, in_ms(windows)


def test_the_exits_are_worked_out_off_the_loop_and_off_the_store_thread(service, monkeypatch):
    screen = busy(service, 60, 12)
    threads = watch_exits(monkeypatch)
    loop_thread = threading.current_thread().name  # asyncio.run runs its loop on this thread
    got = call(service, id=screen["id"])
    assert got["entries"] == 60 and len(threads) == 60
    assert loop_thread not in threads, "the exits were worked out on the service's loop"
    assert not [t for t in threads if t.startswith(store_module.THREAD_PREFIX)], (
        "the exits were worked out on the store thread: the feed's writes wait behind them"
    )


def test_the_work_stops_once_the_budget_is_spent(service, monkeypatch):
    screen = busy(service, 200, 20)
    threads = watch_exits(monkeypatch)
    service.monotonic = lambda: 0.0 if len(threads) < 30 else 5.0  # spent after 30 entries
    with pytest.raises(ApiError) as caught:
        call(service, id=screen["id"])
    # most of today's 200 entries were not worked out: a retry cannot do better until 16:15
    # (v0.18.0 verifier V2; before, "Try again in a minute" all day)
    assert (caught.value.code, caught.value.message) == TOO_MANY
    assert caught.value.message == (
        "This screen has too many of today's entries to work out during the day. They are "
        "measured after 16:15."
    )
    assert len(threads) == 30, f"{len(threads)} entries were worked out past the budget"


def test_a_budget_spent_after_todays_entries_are_worked_out_says_try_again(service, monkeypatch):
    """A loaded box, not a busy screen: every entry of today was worked out and the report ran
    long, so trying again in a minute can succeed."""
    screen = busy(service, 40, 8)
    spent = {"now": 0.0}
    report = forward.report

    def slow(*args, **kwargs):
        spent["now"] = 5.0
        return report(*args, **kwargs)

    monkeypatch.setattr(forward, "report", slow)
    service.monotonic = lambda: spent["now"]
    with pytest.raises(ApiError) as caught:
        call(service, id=screen["id"])
    assert (caught.value.code, caught.value.message) == TOO_LONG
