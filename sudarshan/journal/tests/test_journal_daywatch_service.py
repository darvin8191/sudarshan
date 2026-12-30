"""The journal keeps the day's P&L by the minute (N12.2): ticks through the feed link's own
``on_tick``, the minute rows, the previous close a carried trade is measured from, a restart,
the price's age and the loop left free. Against fakes on 127.0.0.1; every value is synthetic."""

from __future__ import annotations

import asyncio
import json
import logging
import time

import pytest
from test_journal_capture import DAY, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_capture import rig as rig  # noqa: F401  (a fixture)

from sudarshan.journal import daywatch as watch_module
from sudarshan.journal.daywatch import DayWatch, daywatch_for
from sudarshan.journal.feedlink import excursions_for
from sudarshan.journal.store import JournalStore, Scope, StoreError
from sudarshan.tasks import cancel_and_wait

OWNER = Scope.owner()
KEY = "NSE_FO|50001"
OTHER = "NSE_FO|50002"
BEFORE = 20261106  # the Friday before DAY (Monday 9 Nov 2026)


def tick(ltp: float, cp: float | None = None) -> bytes:
    body = {"key": KEY, "ltp": ltp, "ltt": 1, "ts_recv": 1}
    if cp is not None:
        body["cp"] = cp
    return json.dumps(body).encode()


def seed(store, legs, *, key=KEY, side="long", mode="live", status="open"):
    """One trade with its fills and legs, as the pairing keeps them. ``legs`` are
    (role, qty, price_u, day, "HH:MM:SS")."""
    now = ist_ms(DAY, "09:00:00")

    def write(tx):
        ids = []
        for n, (role, qty, price, day, clock) in enumerate(legs):
            buy = (role == "entry") == (side == "long")
            trade_id = f"{key}-{mode}-{len(legs)}-{n}-{day}-{clock}"
            tx.fills_upsert([{
                "mode": mode, "day": day, "trade_id": trade_id, "order_id": "o-" + trade_id,
                "exchange": "NFO", "symbol": "NIFTY25NOV2625000CE", "instrument_key": key,
                "product": "NRML", "action": "BUY" if buy else "SELL", "qty": qty,
                "price_u": price, "value_paise": qty * price // 100,
                "exch_ts_ms": ist_ms(day, clock), "source": "stream_read",
            }], now)  # fmt: skip
            ids.append((tx.fills_by_trade(mode, [trade_id])[trade_id]["id"], role, qty))
        entries = [leg for leg in legs if leg[0] == "entry"]
        exits = [leg for leg in legs if leg[0] == "exit"]
        entry_qty = sum(leg[1] for leg in entries)
        entry_u = sum(leg[1] * leg[2] for leg in entries)
        trip = tx.trip_insert({
            "mode": mode, "exchange": "NFO", "symbol": "NIFTY25NOV2625000CE",
            "instrument_key": key, "product": "NRML", "product_class": "carry", "side": side,
            "qty_max": entry_qty, "entry_qty": entry_qty, "exit_qty": sum(x[1] for x in exits),
            "entry_value_u": entry_u, "exit_value_u": sum(x[1] * x[2] for x in exits),
            "entry_avg_u": entry_u // entry_qty, "opened_ms": ist_ms(entries[0][3], entries[0][4]),
            "open_day": entries[0][3], "status": status,
            "close_day": exits[-1][3] if status == "closed" else None,
        }, now)  # fmt: skip
        tx.legs_replace(trip, ids, now)
        return trip

    return store.write(OWNER, write)


def minutes(rig):  # noqa: F811
    return rig.svc.store.read(OWNER, lambda tx: tx.day_minutes("live", DAY))


def at(rig, clock: str) -> int:  # noqa: F811
    rig.now = ist_ms(DAY, clock)
    return rig.now


async def made(rig) -> DayWatch:  # noqa: F811
    watch = daywatch_for(rig.svc)
    await watch.sync()
    return watch


async def closed(rig) -> None:  # noqa: F811
    for name in ("daywatch", "excursions"):
        part = rig.svc.parts.pop(name, None)
        if part is not None and hasattr(part, "aclose"):
            await part.aclose()


def test_ticks_through_the_feed_links_own_on_tick_make_the_days_minutes(rig):  # noqa: F811
    """A long 65 bought today at 100.00: 104 then 97 inside 10:31, 110 in 10:32. The rows are
    each minute's last figure with the minute's own high and low; a minute with nothing new
    writes nothing."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        feed = excursions_for(rig.svc)
        health = json.dumps({"started_at": "s", "subscriptions_live": True,
                             "last_message_age_s": 1.0}).encode()  # fmt: skip
        try:
            feed.on_health(health)
            feed.on_tick(KEY, tick(104.0))  # the seam: the tracker's own entry point
            high_ms = rig.now
            at(rig, "10:31:40")
            feed.on_tick(KEY, tick(97.0))
            low_ms = rig.now
            feed.on_tick("NSE_FO|999", tick(1.0))  # not a live trade's key: no part
            at(rig, "10:32:00")
            first = await watch.minute_end()
            at(rig, "10:32:20")
            feed.on_tick(KEY, tick(110.0))
            at(rig, "10:33:00")
            await watch.minute_end()
            at(rig, "10:33:59")
            feed.on_health(health)
            feed.claimed = (KEY,)
            at(rig, "10:34:00")
            assert await watch.minute_end() is None  # nothing new in 10:33
            return first, high_ms, low_ms
        finally:
            await closed(rig)

    first, high_ms, low_ms = scenario(rig, go)
    assert first == {"minute": 10 * 60 + 31, "pnl_paise": -19_500, "open_trades": 1,
                     "complete": True, "high_paise": 26_000, "high_ms": high_ms,
                     "low_paise": -19_500, "low_ms": low_ms}  # fmt: skip
    rows = minutes(rig)
    assert [(r["minute"], r["pnl_paise"], r["complete"]) for r in rows] == [
        (631, -19_500, True), (632, 65_000, True),
    ]  # fmt: skip
    assert rig.svc.counts["day_watch"] == "recording" and rig.svc.counts["day_waiting"] == 0
    assert "paise" not in json.dumps(rig.svc.health())  # health: counts and words, no money


def test_a_carried_trade_is_measured_from_the_feeds_previous_close_and_a_restart_keeps_it(rig):  # noqa: F811
    """Bought on Friday at 90.00; the feed's previous close is 100.00; at 104.00 the day is
    4 x 65, not 14 x 65. A new process reads the close and the day's best back."""
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        watch.on_tick(KEY, tick(104.0, cp=100.0))
        assert watch.figure["pnl_paise"] == 26_000 and not watch.figure["approximate"]
        watch.on_tick(KEY, tick(108.0, cp=55.0))  # a later cp never replaces the day's first
        assert watch.figure["pnl_paise"] == 52_000
        at(rig, "10:32:00")
        await watch.minute_end()
        # the process starts again
        rig.svc.parts.pop("daywatch")
        again = DayWatch(rig.svc)
        at(rig, "10:32:30")
        await again.sync()
        assert again.bases == {KEY: 1_000_000} and again.state["best"][0] == 52_000
        again.on_tick(KEY, tick(104.0))  # no cp on this one: the kept close is used
        return again.figure
    figure = None
    try:
        figure = scenario(rig, go)
    finally:
        asyncio.run(closed(rig))
    assert figure["pnl_paise"] == 26_000 and figure["approximate"] is False


def test_a_carried_trade_has_no_part_in_today_before_its_market_opens(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])

    async def go():
        at(rig, "08:10:00")
        watch = await made(rig)
        try:
            watch.on_tick(KEY, tick(104.0, cp=100.0))  # yesterday's last trade, before the open
            at(rig, "08:11:00")
            row = await watch.minute_end()
            return watch.figure, watch.bases, row
        finally:
            await closed(rig)

    assert scenario(rig, go) == (None, {}, None) and minutes(rig) == []
    assert rig.svc.counts["day_watch"] == "no live trade today"


def test_a_price_older_than_60_s_holds_the_figure_back_and_health_says_so(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        feed = excursions_for(rig.svc)
        try:
            watch.on_tick(KEY, tick(104.0))
            at(rig, "10:32:00")
            await watch.minute_end()
            at(rig, "10:33:00")  # 115 s after the tick, and the feed has said nothing
            stale = await watch.minute_end()
            said = rig.svc.counts["day_watch"]
            # the feed says its connection is delivering and holds our claim: the last price
            # is the price, however long ago the contract traded
            feed.claimed = (KEY,)
            watch.on_health({"started_at": "one", "subscriptions_live": True,
                             "last_message_age_s": 2.5})  # fmt: skip
            assert watch.refresh(rig.now)["fresh"] is False  # heard before this feed started
            watch.on_tick(KEY, tick(104.0))
            at(rig, "10:35:00")
            watch.on_health({"started_at": "one", "subscriptions_live": True,
                             "last_message_age_s": 2.5})  # fmt: skip
            vouched = watch.refresh(rig.now)["fresh"]
            watch.on_health({"started_at": "one", "subscriptions_live": True,
                             "last_message_age_s": 75.0})  # fmt: skip
            at(rig, "10:36:30")
            quiet = watch.refresh(rig.now)["fresh"]
            return stale, said, vouched, quiet
        finally:
            await closed(rig)

    stale, said, vouched, quiet = scenario(rig, go)
    assert (stale["complete"], stale["pnl_paise"], stale["high_paise"]) == (False, 26_000, None)
    assert said == "waiting for a price on 1 open trade"
    assert vouched is True and quiet is False


def test_a_key_with_no_price_is_asked_of_the_feeds_snapshot_once(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    rig.feed.down = False
    rig.feed.ticks[KEY] = {"ltp": 103.0, "cp": 99.0, "ts_recv": ist_ms(DAY, "10:30:50")}

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await watch.sync()
            await watch.sync()
            return watch.figure
        finally:
            await closed(rig)

    figure = scenario(rig, go)
    assert figure["pnl_paise"] == 19_500 and figure["fresh"] is True
    asked = [c for c in rig.feed.calls if c[1] == "/snapshot"]
    assert len(asked) == 1 and asked[0][2]["keys"] == KEY


def test_e71_a_contract_traded_again_is_not_measured_from_the_first_trades_last_price(rig):  # noqa: F811
    """Bought at 100.00, sold at 130.00; an hour later bought again at 100.00. The feed did not
    follow the contract in between and keeps the 130.00: a second trade 1,950 up that never was,
    in the day's best and at the owner's profit level."""
    first = [("entry", 65, 1_000_000, DAY, "10:01:00"), ("exit", 65, 1_300_000, DAY, "10:30:00")]
    rig.feed.down = False

    async def go():
        opened = seed(rig.svc.store, first[:1])
        at(rig, "10:29:50")
        watch = await made(rig)
        alive = {"started_at": "one", "subscriptions_live": True, "last_message_age_s": 2.5}
        excursions_for(rig.svc).claimed = (KEY,)  # followed while a trade of it is open
        try:
            watch.on_health(alive)
            watch.on_tick(KEY, tick(130.0))
            assert watch.figure["pnl_paise"] == 195_000
            rig.svc.store.write(OWNER, lambda tx: tx.trip_forget(opened))
            seed(rig.svc.store, first, status="closed")  # paired again, as the exit's fill came
            at(rig, "10:30:05")
            await watch.sync()
            assert (watch.figure["pnl_paise"], watch.figure["open_trades"]) == (195_000, 0)
            seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "11:30:00")])
            kept = {"ltp": 130.0, "cp": 99.0, "ts_recv": ist_ms(DAY, "10:29:59"), "current": False}
            rig.feed.ticks[KEY] = kept
            at(rig, "11:30:02")
            watch.on_health(alive)
            await watch.sync()
            waits = dict(watch.figure)
            watch.on_tick(KEY, tick(99.0))
            return waits, dict(watch.figure), watch.state["best"]
        finally:
            await closed(rig)

    waits, figure, best = scenario(rig, go)
    assert waits["fresh"] is False and waits["waiting"] == 1
    assert figure["pnl_paise"] == 195_000 - 6_500 and figure["fresh"] is True
    assert best[0] == 195_000, "the day's best is the first trade's, never the two together"


def test_sandbox_trades_and_trades_closed_before_today_are_not_read(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")], mode="sandbox")
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00"),
                         ("exit", 65, 950_000, BEFORE, "11:00:00")], key=OTHER, status="closed")  # fmt: skip

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            return watch.trades, watch.keys
        finally:
            await closed(rig)

    assert scenario(rig, go) == ([], frozenset())


def test_the_minutes_write_leaves_the_loop_free(rig, monkeypatch):  # noqa: F811
    """The row's write waits on the store thread, never on the loop: with a disk that takes
    0.4 s the loop's longest stall stays far under it. The same write made on the loop is
    measured beside it, so the test cannot pass vacuously."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    real = JournalStore._write_here

    def slow(self, who, fn):
        time.sleep(0.4)
        return real(self, who, fn)

    async def longest_gap(write) -> float:
        gaps: list[float] = []
        last = [time.perf_counter()]

        async def beat():
            while True:
                await asyncio.sleep(0.005)
                now = time.perf_counter()
                gaps.append(now - last[0])
                last[0] = now

        beater = asyncio.create_task(beat())
        try:
            await asyncio.sleep(0.02)
            gaps.clear()
            last[0] = time.perf_counter()
            await write()
            await asyncio.sleep(0.02)
            return max(gaps)
        finally:
            await cancel_and_wait(beater)

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            watch.on_tick(KEY, tick(104.0))
            at(rig, "10:32:00")
            monkeypatch.setattr(JournalStore, "_write_here", slow)

            async def blocking():
                rig.svc.store.write(OWNER, lambda tx: tx.day_bases_put("live", DAY, {}, 1))

            held = await longest_gap(blocking)
            free = await longest_gap(watch.minute_end)
            return held, free
        finally:
            await closed(rig)

    held, free = scenario(rig, go)
    assert held >= 0.3, f"the blocking write held the loop only {held * 1000:.0f} ms"
    assert free < 0.2, f"the loop stood still for {free * 1000:.0f} ms"
    assert len(minutes(rig)) == 1


def test_rows_past_keeping_are_removed_when_a_day_starts(rig):  # noqa: F811
    old, kept = 20250901, 20261001
    row = {"minute": 600, "pnl_paise": 1, "open_trades": 0, "complete": True, "high_paise": None,
           "high_ms": None, "low_paise": None, "low_ms": None}  # fmt: skip

    def write(tx):
        for day in (old, kept):
            tx.day_minute_put("live", day, row, 1)
            tx.day_bases_put("live", day, {KEY: 5}, 1)

    rig.svc.store.write(OWNER, write)

    async def go():
        at(rig, "10:31:05")
        await made(rig)
        await closed(rig)

    scenario(rig, go)
    read = lambda day: rig.svc.store.read(  # noqa: E731
        OWNER, lambda tx: (tx.day_minutes("live", day), tx.day_bases("live", day)))
    assert read(old) == ([], {}) and len(read(kept)[0]) == 1 and read(kept)[1] == {KEY: 5}
    assert watch_module.KEEP_DAYS == 400


def test_the_job_is_registered_once():
    from sudarshan.journal import service as service_module

    book: dict = {}
    real = service_module.JOBS
    service_module.JOBS = book
    try:
        orig = service_module.job
        service_module.job = lambda name, registry=None: orig(name, book)
        watch_module.register_jobs()
    finally:
        service_module.JOBS, service_module.job = real, orig
    assert list(book) == ["daywatch"]


@pytest.mark.parametrize("doc", [None, [], {"started_at": 5}, {"subscriptions_live": True}])
def test_a_health_message_that_says_nothing_vouches_for_nothing(rig, doc):  # noqa: F811
    watch = DayWatch(rig.svc)
    watch.on_health(doc)
    assert watch.feed_ok_ms is None


# ---- levels (N12.3): told once, through the reports' own announce path -------------------------
from sudarshan.journal import reports  # noqa: E402
from sudarshan.journal.core import kinds, words  # noqa: E402
from sudarshan.journal.errors import ApiError  # noqa: E402
from sudarshan.journal.ops import REGISTRY  # noqa: E402
from sudarshan.journal.ops import common as ops_common  # noqa: E402
from sudarshan.journal.views import fields_of  # noqa: E402
from sudarshan.ops.events import read_events  # noqa: E402


async def op(rig, name, purpose="api", **args):  # noqa: F811
    token = ops_common.CALLER.set(ops_common.Caller(purpose, "x"))
    try:
        return await REGISTRY[name](rig.svc, args)
    finally:
        ops_common.CALLER.reset(token)


def notices(rig):  # noqa: F811
    return rig.svc.store.read(OWNER, lambda tx: tx.rows("report", kind="day_level"))


def lines(rig):  # noqa: F811
    return [e for e in read_events(reports.spool_of(rig.svc)) if e.kind == "report"]


async def settle(watch) -> None:
    while watch._speaking:
        await asyncio.gather(*list(watch._speaking))


def test_no_level_set_sends_nothing_however_the_day_goes(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            for price in (40.0, 400.0, 1.0):
                watch.on_tick(KEY, tick(price))
            await settle(watch)
            return await op(rig, "day_levels_get")
        finally:
            await closed(rig)

    levels = scenario(rig, go)
    assert levels == {"loss_paise": None, "profit_paise": None, "giveback_pct": None,
                      "giveback_floor_paise": None, "version": 1, "spoken": []}  # fmt: skip
    assert notices(rig) == [] and lines(rig) == []


def test_a_loss_level_reached_is_told_once_across_ticks_and_a_restart(rig):  # noqa: F811
    """Long 65 at 100.00, loss level 150.00. At 97.00 the day is -195.00: one message, kept
    and announced once however many ticks follow and after the process starts again."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        done = await op(rig, "day_levels_set", version=1, loss_paise=15_000)
        assert done["version"] == 2 and watch.levels["loss_paise"] == 15_000  # read at once
        watch.on_tick(KEY, tick(98.0))  # -130.00: not yet
        await settle(watch)
        assert notices(rig) == []
        at(rig, "10:42:07")
        watch.on_tick(KEY, tick(97.0))
        watch.on_tick(KEY, tick(96.0))  # before the first message is even kept
        await settle(watch)
        watch.on_tick(KEY, tick(95.0))
        await settle(watch)
        spoken = (await op(rig, "day_levels_get"))["spoken"]
        rig.svc.parts.pop("daywatch")
        again = DayWatch(rig.svc)
        at(rig, "10:50:00")
        await again.sync()
        again.on_tick(KEY, tick(90.0))
        await settle(again)
        return spoken, again.spoken

    try:
        spoken, kept = scenario(rig, go)
    finally:
        asyncio.run(closed(rig))
    (row,) = notices(rig)
    assert spoken == ["loss"] and kept == {"loss": 15_000}
    assert row["period_key"] == f"{DAY}-loss-15000" and row["announced_ms"] is not None
    assert row["text"].split("\n") == [
        "सुदर्शन · SUDARSHAN",
        "Mon 9 Nov · Day's P&L",
        "Today's P&L reached −₹150.00 (your loss level) at 10:42:07.",
        "Now −₹195.00 from 1 open position and 0 closed.",
        row["text"].split("\n")[4],
    ]
    assert row["text"].split("\n")[4].startswith("From your fills, before charges (est. ₹")
    (line,) = lines(rig)
    assert (line.fact("report"), line.fact("report_kind")) == (str(row["id"]), "day_level")


def test_a_level_is_never_judged_on_a_price_older_than_60_s(rig):  # noqa: F811
    """Fails if the rule were wrong: one trade's tick takes the day far past the level while
    the other trade's price is 2 minutes old. Nothing is told until that price is young again."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:02:00")], key=OTHER)

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=5_000)
            watch.on_tick(KEY, tick(100.0))
            at(rig, "10:33:10")
            watch.on_tick(OTHER, tick(90.0))  # -650.00, and the first trade's price is old
            figure = dict(watch.figure)
            await watch.minute_end()
            await settle(watch)
            before = len(notices(rig))
            watch.on_tick(KEY, tick(100.0))  # the price is young again: now it may speak
            await settle(watch)
            return figure, before
        finally:
            await closed(rig)

    figure, before = scenario(rig, go)
    assert figure["pnl_paise"] == -65_000 and figure["fresh"] is False and before == 0
    assert figure["waiting"] == 1 and len(notices(rig)) == 1


def test_a_level_moved_further_out_speaks_again_and_a_nearer_one_does_not(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=10_000)
            watch.on_tick(KEY, tick(98.0))  # -130.00
            await settle(watch)
            await op(rig, "day_levels_set", version=2, loss_paise=5_000)  # nearer
            watch.on_tick(KEY, tick(97.9))
            await settle(watch)
            nearer = len(notices(rig))
            await op(rig, "day_levels_set", version=3, loss_paise=20_000)  # further out
            watch.on_tick(KEY, tick(96.0))  # -260.00
            await settle(watch)
            return nearer
        finally:
            await closed(rig)

    assert scenario(rig, go) == 1
    assert sorted(r["period_key"] for r in notices(rig)) == [
        f"{DAY}-loss-10000", f"{DAY}-loss-20000",
    ]  # fmt: skip
    assert len(lines(rig)) == 2


def test_a_message_that_could_not_be_kept_is_tried_again_and_still_goes_once(rig, monkeypatch):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    real, failed = reports.archive, []

    async def broken(*args, **kwargs):
        if not failed:
            failed.append(1)
            raise RuntimeError("the disk is full")
        return await real(*args, **kwargs)

    monkeypatch.setattr(reports, "archive", broken)

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=10_000)
            watch.on_tick(KEY, tick(98.0))
            await settle(watch)
            assert watch.spoken == {} and notices(rig) == []
            watch.on_tick(KEY, tick(98.0))  # within the pause: nothing is tried
            await settle(watch)
            assert notices(rig) == []
            at(rig, "10:32:10")
            watch.on_tick(KEY, tick(98.0))
            await settle(watch)
        finally:
            await closed(rig)

    scenario(rig, go)
    assert len(notices(rig)) == 1 and len(lines(rig)) == 1


def test_the_levels_op_checks_what_it_is_given(rig):  # noqa: F811
    async def go():
        refused = []
        for args in ({"loss_paise": 0}, {"loss_paise": -500}, {"profit_paise": 99},
                     {"giveback_pct": 100}, {"giveback_pct": 0}, {"loss_paise": True},
                     {"giveback_pct": 40}, {"giveback_floor_paise": 300_000}):  # fmt: skip
            try:
                await op(rig, "day_levels_set", version=1, **args)
            except ApiError as exc:
                refused.append((exc.status, exc.code))
        ok = await op(rig, "day_levels_set", version=1, giveback_pct=40,
                      giveback_floor_paise=300_000, profit_paise=400_000)  # fmt: skip
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=500_000)
        except ApiError as exc:
            refused.append((exc.status, exc.code))
        cleared = await op(rig, "day_levels_set", version=2, profit_paise=None)
        return refused, ok, cleared, await op(rig, "day_levels_get"), await op(rig, "settings_get")

    refused, ok, cleared, levels, settings = scenario(rig, go)
    assert refused == [(400, "bad_request")] * 6 + [(422, "refused")] * 2 + [
        (409, "version_conflict")
    ]
    assert (ok["version"], cleared["version"]) == (2, 3)
    assert levels == {"loss_paise": None, "profit_paise": None, "giveback_pct": 40,
                      "giveback_floor_paise": 300_000, "version": 3, "spoken": []}  # fmt: skip
    assert set(levels) == set(fields_of("DayLevels"))
    assert settings["eod_on"] is True and settings["version"] == 3  # the reports' settings stay


def test_the_days_curve_is_the_kept_minutes_and_the_figure_of_now(rig):  # noqa: F811
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])

    async def go():
        at(rig, "10:31:05")
        empty = await op(rig, "day_curve")
        watch = await made(rig)
        try:
            watch.on_tick(KEY, tick(104.0))
            best_ms = rig.now
            at(rig, "10:32:00")
            await watch.minute_end()
            at(rig, "10:32:10")
            watch.on_tick(KEY, tick(99.0))
            return empty, await op(rig, "day_curve"), best_ms, rig.now
        finally:
            await closed(rig)

    empty, curve, best_ms, now = scenario(rig, go)
    assert empty == {"day": DAY, "points": [], "best": None, "worst": None, "now": None}
    assert curve == {
        "day": DAY,
        "points": [{"minute": 631, "pnl_paise": 26_000, "complete": True}],
        "best": {"pnl_paise": 26_000, "at_ms": best_ms},
        "worst": {"pnl_paise": -6_500, "at_ms": now},
        "now": {"pnl_paise": -6_500, "open_trades": 1, "closed_trades": 0, "fresh": True,
                "waiting": 0, "approximate": False, "at_ms": now},
    }  # fmt: skip
    assert set(curve) == set(fields_of("DayCurve"))
    assert set(curve["now"]) == set(fields_of("DayNow"))


def test_a_levels_message_is_never_listed_as_a_report_but_the_desk_can_read_it(rig):  # noqa: F811
    async def go():
        report_id, _ = await reports.archive(rig.svc, "day_level", f"{DAY}-loss-15000",
                                             "सुदर्शन · SUDARSHAN\nx_y", {}, rig.now)  # fmt: skip
        listed = await op(rig, "reports_list")
        got = await op(rig, "report_get", purpose="delivery", id=report_id)
        try:
            await op(rig, "report_build", kind="day_level")
        except ApiError as exc:
            return listed, got, exc.status
        return listed, got, None

    listed, got, status = scenario(rig, go)
    assert listed == [] and got["text"].endswith("x\\_y") and status == 400
    assert "day_level" not in kinds.REPORT_KINDS and kinds.NOTICE_KINDS == ("day_level", "unsent")


def test_the_levels_words():
    assert words.day_level("profit", 400_000, DAY, 412_050, ist_ms(DAY, "11:05:09"), 2, 3,
                           31_000).split("\n")[2:] == [
        "Today's P&L reached +₹4,000.00 (your profit level) at 11:05:09.",
        "Now +₹4,120.50 from 2 open positions and 3 closed.",
        "From your fills, before charges (est. ₹310.00).",
    ]  # fmt: skip
    gave = words.day_level("giveback", 40, DAY, 300_000, ist_ms(DAY, "12:15:30"), 1, 0, None,
                           [500_000, ist_ms(DAY, "10:42:11")], approximate=True).split("\n")  # fmt: skip
    assert gave[2:] == [
        "Today's P&L gave back 40% of its best: best +₹5,000.00 at 10:42, now +₹3,000.00 at "
        "12:15:30.",
        "From 1 open position and 0 closed.",
        "From your fills, before charges.",
        words.DAY_APPROXIMATE,
    ]
    assert gave[0] == words.HEADER


# ---- the day report's line (N12.5) --------------------------------------------------------------
def test_the_day_report_says_the_days_best_worst_and_minutes_below_zero(rig):  # noqa: F811
    best_ms, worst_ms = ist_ms(DAY, "10:42:10"), ist_ms(DAY, "09:31:40")
    row = lambda minute, pnl, **more: {  # noqa: E731
        "minute": minute, "pnl_paise": pnl, "open_trades": 1, "complete": True,
        "high_paise": pnl, "high_ms": best_ms, "low_paise": pnl, "low_ms": worst_ms, **more}  # fmt: skip

    def write(tx):
        tx.day_close_put("live", DAY, {"read_at": 1, "realised_paise": 300_000,
                                       "unrealised_paise": 0}, 1)  # fmt: skip
        tx.day_minute_put("live", DAY, row(571, -115_000), 1)
        tx.day_minute_put("live", DAY, row(572, -40_000, complete=False, high_paise=None,
                                           high_ms=None, low_paise=None, low_ms=None), 1)  # fmt: skip
        tx.day_minute_put("live", DAY, row(573, -5_000, low_ms=worst_ms + 99), 1)
        tx.day_minute_put("live", DAY, row(642, 420_000), 1)

    rig.svc.store.write(OWNER, write)
    rig.now = ist_ms(DAY, "15:50:00")
    scenario(rig, lambda: reports.build_eod(rig.svc, DAY, rig.now))
    (report,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("report", kind="eod"))
    # two complete minutes ended below zero; the incomplete one is not counted
    assert (
        "Day's path: best +₹4,200.00 at 10:42 · worst −₹1,150.00 at 09:31 · 2 minutes below zero"
        in report["text"].split("\n")
    )


def test_a_day_with_nothing_recorded_has_no_path_line(rig):  # noqa: F811
    rig.svc.store.write(OWNER, lambda tx: tx.day_close_put("live", DAY, {"read_at": 1}, 1))
    rig.now = ist_ms(DAY, "15:50:00")
    scenario(rig, lambda: reports.build_eod(rig.svc, DAY, rig.now))
    (report,) = rig.svc.store.read(OWNER, lambda tx: tx.rows("report", kind="eod"))
    assert "Day's path" not in report["text"]
    assert words.day_path_line([5, 1], [5, 1], 0).endswith("never below zero")


def test_a_level_reached_while_a_price_was_old_is_told_at_the_minute_once_the_feed_vouches(rig):  # noqa: F811
    """No tick comes after the figure turns fresh again: the minute's end judges it."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:02:00")], key=OTHER)
    health = {"started_at": "one", "subscriptions_live": True, "last_message_age_s": 1.0}

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=5_000)
            watch.on_health(health)
            watch.on_tick(KEY, tick(100.0))
            at(rig, "10:33:10")
            watch.on_tick(OTHER, tick(90.0))  # past the level, the first trade's price old
            await settle(watch)
            before = len(notices(rig))
            excursions_for(rig.svc).claimed = (KEY, OTHER)
            at(rig, "10:33:50")
            watch.on_health(health)  # the feed is delivering and holds both keys
            at(rig, "10:34:00")
            await watch.minute_end()
            await settle(watch)
            return before
        finally:
            await closed(rig)

    assert scenario(rig, go) == 0 and len(notices(rig)) == 1


# ---- v0.23.0 server review: H1, H2, L1, M3 ----------------------------------------------------
HEALTH = {"started_at": "one", "subscriptions_live": True, "last_message_age_s": 1.0}


def test_a_last_session_price_is_not_fresh_at_the_open_and_no_level_is_judged_on_it(rig):  # noqa: F811
    """Review H1, the reviewer's own probe. Long 65 from 90.00 on Friday, last heard at 104.00
    at Friday's close; the journal ran over the weekend and the feed never restarted. Levels:
    profit 800.00, gave back 50% once above 500.00. On Monday the 09:15 minute ends before the
    first tick: the figure from the entry (+910.00) is not fresh, is not the day's best and
    tells nothing. The first tick (104.00, previous close 100.00) makes the day +260.00."""
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])

    async def go():
        rig.now = ist_ms(BEFORE, "15:29:00")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, profit_paise=80_000, giveback_pct=50,
                     giveback_floor_paise=50_000)  # fmt: skip
            excursions_for(rig.svc).claimed = (KEY,)
            watch.on_health(HEALTH)
            rig.now = ist_ms(BEFORE, "15:29:30")
            watch.on_tick(KEY, tick(104.0, cp=95.0))
            await settle(watch)
            friday = len(notices(rig))
            at(rig, "09:15:20")
            watch.on_health(HEALTH)  # the feed is delivering and holds the key
            at(rig, "09:16:00")
            row = await watch.minute_end()
            await settle(watch)
            opening = (dict(watch.figure or {}), watch.state["best"], row, len(notices(rig)))
            at(rig, "09:16:10")
            watch.on_tick(KEY, tick(104.0, cp=100.0))
            await settle(watch)
            return friday, opening, dict(watch.figure), watch.state["best"], len(notices(rig))
        finally:
            await closed(rig)

    friday, (figure, best, row, told), first, best_after, told_after = scenario(rig, go)
    assert figure == {} or figure["fresh"] is False
    assert best is None and told == friday  # nothing judged, nothing recorded as the best
    assert row is None or (row["complete"] is False and row["high_paise"] is None)
    assert (first["pnl_paise"], first["fresh"], first["approximate"]) == (26_000, True, False)
    assert best_after[0] == 26_000 and told_after == friday


def test_two_carried_trades_one_ticked_the_other_still_at_the_last_sessions_price(rig):  # noqa: F811
    """Review H1, the usual morning: the first tick of one refreshes the figure while the
    other still holds Friday's price, vouched by the feed's health message. It waits."""
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")], key=OTHER)

    async def go():
        rig.now = ist_ms(BEFORE, "15:29:30")
        watch = await made(rig)
        try:
            excursions_for(rig.svc).claimed = (KEY, OTHER)
            watch.on_health(HEALTH)
            watch.on_tick(KEY, tick(104.0, cp=95.0))
            watch.on_tick(OTHER, tick(104.0, cp=95.0))
            at(rig, "09:15:02")
            await watch.sync()
            watch.on_health(HEALTH)
            watch.on_tick(KEY, tick(104.0, cp=100.0))
            return dict(watch.figure), watch.state["best"], rig.svc.counts["day_watch"]
        finally:
            await closed(rig)

    figure, best, said = scenario(rig, go)
    assert figure["fresh"] is False and figure["waiting"] == 1 and best is None
    assert said == "waiting for a price on 1 open trade"


def test_after_the_close_a_price_last_heard_on_an_earlier_day_is_not_todays(rig):  # noqa: F811
    """Review L1: the feed was down across the session. After the close the only price is
    Friday's: the figure waits, and no level is judged on it."""
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])
    rig.feed.down = False
    rig.feed.ticks[KEY] = {"ltp": 40.0, "cp": 95.0, "ts_recv": ist_ms(BEFORE, "15:29:50")}

    async def go():
        at(rig, "16:10:00")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=5_000)
            figure = watch.refresh(rig.now)
            await settle(watch)
            return figure
        finally:
            await closed(rig)

    figure = scenario(rig, go)
    assert figure["fresh"] is False and figure["waiting"] == 1 and notices(rig) == []


def test_a_kept_tick_of_an_earlier_session_gives_a_price_but_never_todays_previous_close(rig):  # noqa: F811
    """Review H2, the reviewer's probe. Thursday closed 95, Friday 100. The journal starts on
    Monday at 08:00 and the feed's kept tick is Friday's (ltp 100, cp 95). Its ``cp`` is the
    close before Friday: not today's. The first tick of today (104, cp 100) gives it."""
    seed(rig.svc.store, [("entry", 65, 900_000, BEFORE, "10:00:00")])
    rig.feed.down = False
    rig.feed.ticks[KEY] = {"ltp": 100.0, "cp": 95.0, "ts_recv": ist_ms(BEFORE, "15:29:50")}

    async def go():
        at(rig, "08:00:00")
        watch = await made(rig)
        try:
            early = (dict(watch.bases), watch.prices.get(KEY, (None,))[0])
            at(rig, "09:15:05")
            watch.on_tick(KEY, tick(104.0, cp=100.0))
            at(rig, "09:16:00")
            await watch.minute_end()
            kept = rig.svc.store.read(OWNER, lambda tx: tx.day_bases("live", DAY))
            return early, dict(watch.figure), dict(watch.bases), dict(kept)
        finally:
            await closed(rig)

    early, figure, bases, kept = scenario(rig, go)
    assert early == ({}, 1_000_000)  # a price only
    assert (figure["pnl_paise"], figure["approximate"]) == (26_000, False)
    assert bases == {KEY: 1_000_000} and kept == {KEY: 1_000_000}


def test_a_level_kept_but_not_announced_is_tried_again_also_after_a_restart(rig, monkeypatch):  # noqa: F811
    """Review M3: the spool line could not be written. The row is kept, but the level has not
    spoken: it is tried again after the pause, and a process that starts again in between
    reads the row as not spoken and announces it. One line in the end."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    real, refused = reports.announce_report, []

    def no_spool(*args, **kwargs):  # written in the claim's own transaction (audit d)
        if len(refused) < 2:
            refused.append(1)
            return False
        return real(*args, **kwargs)

    monkeypatch.setattr(reports, "announce_report", no_spool)

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=10_000)
            watch.on_tick(KEY, tick(98.0))
            await settle(watch)
            first = (dict(watch.spoken), len(notices(rig)), len(lines(rig)),
                     notices(rig)[0]["announced_ms"], (await op(rig, "day_levels_get"))["spoken"])  # fmt: skip
            at(rig, "10:32:10")
            watch.on_tick(KEY, tick(98.0))  # after the pause: tried again, refused again
            await settle(watch)
            second = (dict(watch.spoken), len(lines(rig)))
            # the process starts again: the row is there, but it never spoke
            rig.svc.parts.pop("daywatch")
            again = DayWatch(rig.svc)
            at(rig, "10:40:00")
            await again.sync()
            unspoken = dict(again.spoken)
            again.on_tick(KEY, tick(98.0))
            await settle(again)
            again.on_tick(KEY, tick(97.0))
            await settle(again)
            return first, second, unspoken, dict(again.spoken)
        finally:
            await closed(rig)

    first, second, unspoken, spoken = scenario(rig, go)
    assert first == ({}, 1, 0, None, [])  # kept, not announced, not spoken
    assert second == ({}, 0)
    assert unspoken == {} and spoken == {"loss": 10_000}
    (row,) = notices(rig)
    assert row["announced_ms"] is not None and len(lines(rig)) == 1


def test_a_first_read_that_fails_leaves_the_job_running_and_the_next_minute_reads_again(  # noqa: F811
    rig, monkeypatch, caplog
):
    """v0.23.0 audit (c): journal.db did not answer the job's first read, nor the read at the
    first minute's end. The job stays up, says so in the log with the fault, and reads the day
    again at each minute's end, never in a tight loop: the third try reads the trade."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    monkeypatch.setattr(watch_module, "MINUTE_S", 0.2)
    store, tries = rig.svc.store, []
    real = store.read

    def failing(scope, fn):
        tries.append(time.monotonic())
        if len(tries) <= 2:
            raise StoreError("The journal could not be read.", "database is locked")
        return real(scope, fn)

    monkeypatch.setattr(store, "read", failing)

    async def go():
        at(rig, "10:31:05")
        watch = daywatch_for(rig.svc)
        job = asyncio.create_task(watch.run(), name="job-daywatch")
        try:
            deadline = time.monotonic() + 10
            while watch.day != DAY or watch.keys != {KEY}:
                assert not job.done(), "the job ended on the failed read"
                assert time.monotonic() < deadline, "the day was never read again"
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.3)  # and it goes on: a minute's row or not, the job is up
            return job.done(), list(tries)
        finally:
            await cancel_and_wait(job)
            await closed(rig)

    with caplog.at_level(logging.ERROR, logger="sudarshan.journal"):
        done, attempts = scenario(rig, go)
    assert done is False
    # the two reads that failed, then the one that worked, each a minute's end apart
    gaps = [later - earlier for earlier, later in zip(attempts, attempts[1:3], strict=False)]
    assert len(gaps) == 2 and min(gaps) >= 0.04
    faults = [r for r in caplog.records if r.exc_info and r.levelno == logging.ERROR]
    assert any("could not be read when the job started" in r.getMessage() for r in faults)


class Stopped(BaseException):
    """The process ends here: what was written before it stays, nothing after it runs."""


@pytest.mark.parametrize("where", ["before the line", "after the line"])
def test_a_stop_at_the_levels_line_still_tells_it_once_after_the_restart(rig, monkeypatch, where):  # noqa: F811
    """v0.23.0 audit (d): the process stops as the level's line for the report desk is written,
    just before it or just after it, and starts again. Before, the claim was written on its own
    first: stopped before the line, the level read as told and was never told. Now no claim
    stands without its line, and the next try finds a line already written. Told once."""
    seed(rig.svc.store, [("entry", 65, 1_000_000, DAY, "10:01:00")])
    real, stops = reports.record, []

    def stop_once(*args, **kwargs):
        if stops:
            return real(*args, **kwargs)
        stops.append(where)
        if where == "after the line":
            assert real(*args, **kwargs)
        raise Stopped

    monkeypatch.setattr(reports, "record", stop_once)

    async def go():
        at(rig, "10:31:05")
        watch = await made(rig)
        try:
            await op(rig, "day_levels_set", version=1, loss_paise=10_000)
            watch.on_tick(KEY, tick(98.0))
            with pytest.raises(Stopped):
                await settle(watch)
            stopped = (len(lines(rig)), notices(rig)[0]["announced_ms"])
            # the process starts again, on the same journal.db and the same spool
            rig.svc.parts.pop("daywatch")
            again = DayWatch(rig.svc)
            at(rig, "10:40:00")
            await again.sync()
            again.on_tick(KEY, tick(98.0))
            await settle(again)
            return stopped, dict(again.spoken)
        finally:
            await closed(rig)

    (line_count, claimed), spoken = scenario(rig, go)
    assert stops == [where]
    assert claimed is None or line_count == 1  # a claim never stands without its line
    assert spoken == {"loss": 10_000}
    (row,) = notices(rig)
    (line,) = lines(rig)
    assert row["announced_ms"] is not None and line.fact("report") == str(row["id"])


def test_a_levels_rows_go_with_the_minutes_and_the_archives_reports_stay(rig):  # noqa: F811
    """v0.23.0 audit (b): a level's message in the report archive (a ``day_level`` row) is kept
    as long as the day's minutes are, KEEP_DAYS, and goes with them when a day starts. Every
    other report of the archive stays."""
    old, edge_day, kept = 20250901, 20251005, 20261001  # the edge: DAY less 400 days

    def write(tx):
        for day in (old, 20251004, edge_day, kept):
            tx.insert("report", {"kind": "day_level", "period_key": f"{day}-loss-10000",
                                 "built_ms": 1, "text": "x", "rows": {}}, 1)  # fmt: skip
        tx.insert("report", {"kind": "eod", "period_key": str(old), "built_ms": 1, "text": "x",
                             "rows": {}}, 1)  # fmt: skip

    rig.svc.store.write(OWNER, write)

    async def go():
        at(rig, "10:31:05")
        await made(rig)
        await closed(rig)

    scenario(rig, go)
    left = rig.svc.store.read(
        OWNER, lambda tx: sorted((r["kind"], r["period_key"]) for r in tx.rows("report"))
    )
    assert left == [("day_level", f"{edge_day}-loss-10000"), ("day_level", f"{kept}-loss-10000"),
                    ("eod", str(old))]  # fmt: skip
