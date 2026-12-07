"""The journal keeps the day's P&L by the minute (N12.2): ticks through the feed link's own
``on_tick``, the minute rows, the previous close a carried trade is measured from, a restart,
the price's age and the loop left free. Against fakes on 127.0.0.1; every value is synthetic."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from test_journal_capture import DAY, ist_ms, scenario
from test_journal_capture import files as files  # noqa: F401  (a fixture)
from test_journal_capture import rig as rig  # noqa: F401  (a fixture)

from sudarshan.journal import daywatch as watch_module
from sudarshan.journal.daywatch import DayWatch, daywatch_for
from sudarshan.journal.feedlink import excursions_for
from sudarshan.journal.store import JournalStore, Scope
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
