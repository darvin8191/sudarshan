"""M9.20 GA7.7b: the same-day exits of each entry, from the screener's own bars.

The hand-typed vectors (``vectors/forward.json``) go through the pure rule; the job is run on a fake
clock (nothing before 16:15, a holiday nothing at all, an instrument's own gap and a stop of the
service read as pauses, nothing pending ever kept); and the measuring before the day's bars go
is run as a restart after midnight does it, with a real LiveSource and a real store.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from screener_helpers import ms
from test_screener_runtime import Calendar

from sudarshan.alerts.market.clock import Pause
from sudarshan.alerts.market.sessions import key_day, segment_of, sessions_of
from sudarshan.screener import config, forward, forward_job
from sudarshan.screener import store as store_module
from sudarshan.screener.bars import Bar
from sudarshan.screener.runtime import SEEN, LiveSource
from sudarshan.screener.service import JOBS
from sudarshan.screener.store import OWNER, ScreenerStore
from sudarshan.tasks import cancel_and_wait

VECTORS = json.loads((Path(__file__).parent / "vectors" / "forward.json").read_text())
DAY, NEXT = "2026-11-25", "2026-11-26"
SESSION = 20261125
STOCK = "NSE_EQ|INE000A01001"
OTHER = "NSE_EQ|INE000C01003"


def _at(day: str, text: str | None) -> int | None:
    return None if text is None else ms(day, text)


def _bars(day: str, rows) -> list[Bar]:
    out = []
    for start, close in rows:
        begin = ms(day, start)
        out.append(Bar(begin, close, close, close, close, 100, -1, 0, 0, begin + 30_000))
    return out


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda case: case["name"])
def test_the_exit_vectors(case):
    day = case["day"]
    sessions = sessions_of(date.fromisoformat(day), trading_day=True)
    grid = sessions[segment_of(case["key"])]
    raw = case["entry"]
    entry = {
        **raw,
        "candle_end": ms(day, raw["candle_end"]),
        "ran_at": ms(day, raw["ran_at"]),
    }
    found = forward.exits(
        entry,
        _bars(day, case["bars"]),
        grid,
        end=forward.session_end(case["key"], case["symbol"], grid),
        pauses=[Pause(ms(day, a), _at(day, b), "feed") for a, b in case["pauses"]],
        now=_at(day, case["now"]),
        until=forward.print_until(case["key"], sessions),
    )
    wanted = {
        horizon: ({"p": value["p"], "at": ms(day, value["at"])} if "p" in value else value)
        for horizon, value in case["out"].items()
    }
    assert found == wanted


def test_a_move_is_two_places_half_up_and_never_minus_zero():
    assert forward.move(100000, 100500) == Decimal("0.50")
    assert forward.move(30000, 30001) == Decimal("0.00")  # 0.0033...
    assert str(forward.move(30000, 29999)) == "0.00", "a fall that rounds to nothing is -0.00"
    assert forward.move(80000, 80004) == Decimal("0.01")  # 0.005 rounds up
    assert forward.move(80000, 79996) == Decimal("-0.01")
    assert forward.move(142825, 143567) == Decimal("0.52")


# ---- the job and the measuring before a clear --------------------------------------------------
@pytest.fixture
def opened(tmp_path):
    made = ScreenerStore(tmp_path / "screener.db")
    yield made
    made.close()
    store_module.stop()


def entry_row(key=STOCK, symbol="STOCKA", day=DAY, end="10:15", ran="10:15:05", price=100000):
    session = int(day.replace("-", ""))
    return {
        "screen_id": 1, "run_id": ms(day, ran) // 1000 % 10**6, "session": session, "key": key,
        "symbol": symbol, "exchange": "NSE", "tf": "15", "candle_start": ms(day, end) - 900_000,
        "candle_end": ms(day, end), "ran_at": ms(day, ran), "price": price, "rule": "r1",
    }  # fmt: skip


def bar_rows(key: str, day: str, rows) -> list[dict]:
    return [
        {"key": key, "start": b.start, "o": b.o, "h": b.h, "l": b.low, "c": b.c, "v": b.v,
         "oi": None, "atp": None, "src": "ticks", "flags": 0, "cum": None, "last_trade": b.until}
        for b in _bars(day, rows)
    ]  # fmt: skip


DAY_BARS = [["10:14", 100000], ["10:29", 100500], ["10:59", 101000], ["11:29", 99500],
            ["12:44", 102000], ["15:29", 101500]]  # fmt: skip


def kept(opened):
    return {
        e["key"]: e for e in opened.read(OWNER, lambda tx: tx.entries_of(1, 0)) if e["measured_at"]
    }


def test_the_job_measures_the_days_entries_from_16_15_and_never_on_a_holiday(opened):
    def fill(tx):
        tx.entries_put([entry_row(), entry_row(OTHER, "STOCKC", ran="10:15:06")])
        tx.bars_put(bar_rows(STOCK, DAY, DAY_BARS) + bar_rows(OTHER, DAY, DAY_BARS))
        # OTHER was let go at 11:40 and followed again at 12:10: its own gap
        tx.pause_open(SESSION, ms(DAY, "11:40"), "unfollowed", end=ms(DAY, "12:10"), key=OTHER)

    opened.write(OWNER, fill)

    class Holiday(Calendar):
        def is_trading_day(self, day):
            return False

    assert forward_job.measure_today(opened, Holiday(), ms(DAY, "16:20")) == 0
    assert forward_job.measure_today(opened, Calendar(), ms(DAY, "16:14:59")) == 0
    assert kept(opened) == {}
    assert forward_job.measure_today(opened, Calendar(), ms(DAY, "16:15")) == 2
    done = kept(opened)
    assert done[STOCK]["measured_at"] == ms(DAY, "16:15")
    assert done[STOCK]["exits"] == {
        "1": {"p": 100500, "at": ms(DAY, "10:30")},
        "3": {"p": 101000, "at": ms(DAY, "11:00")},
        "5": {"p": 99500, "at": ms(DAY, "11:30")},
        "10": {"p": 102000, "at": ms(DAY, "12:45")},
        "close": {"p": 101500, "at": ms(DAY, "15:30")},
    }
    other = done[OTHER]["exits"]
    assert [other[h].get("why") for h in forward.HORIZONS] == [
        None, None, None, "paused", "paused",
    ], "a horizon past the instrument's own gap was measured"  # fmt: skip
    assert forward_job.measure_today(opened, Calendar(), ms(DAY, "16:16")) == 0, "measured twice"


def test_the_job_keeps_nothing_pending_and_measures_an_evening_entry(opened):
    opened.write(OWNER, lambda tx: tx.bars_put(bar_rows(STOCK, DAY, DAY_BARS)))
    # an entry of a screen edited after the close: its check came after the close
    opened.write(OWNER, lambda tx: tx.entries_put([entry_row(end="15:30", ran="18:00:00")]))
    assert forward_job.measure_today(opened, Calendar(), ms(DAY, "18:00:30")) == 1
    assert {v["why"] for v in kept(opened)[STOCK]["exits"].values()} == {"after_close"}
    # today's report measures on the fly; nothing pending is ever written
    assert not forward.pending({"1": {"why": "late"}})
    assert forward.pending({"1": {"why": forward.PENDING}})
    found = opened.write(
        OWNER,
        lambda tx: forward_job.measure(
            tx, [entry_row(ran="10:15:07")], sessions_of(key_day(SESSION), trading_day=True),
            ms(DAY, "10:40"),
        ),
    )  # fmt: skip
    assert found == 0


def test_the_job_is_registered_and_runs_its_tick_until_stopped(opened):
    assert "forward" in JOBS

    class Service:
        store = opened
        clock = staticmethod(lambda: ms(DAY, "16:30"))

        @staticmethod
        def ensure_calendar():
            return Calendar()

    opened.write(OWNER, lambda tx: tx.entries_put([entry_row()]))

    async def main():
        task = asyncio.create_task(forward_job.run_forward(Service, tick_s=0.01))
        for _ in range(200):
            await asyncio.sleep(0.01)
            if kept(opened):
                break
        await cancel_and_wait(task)

    asyncio.run(main())
    assert kept(opened)[STOCK]["exits"]["1"] == {"why": "no_bars"}, "the bars of the day were kept"


def test_a_restart_after_midnight_measures_yesterdays_entries_before_their_bars_go(opened):
    older = "2026-11-24"

    def fill(tx):
        tx.entries_put(
            [
                entry_row(),  # yesterday, 10:15
                entry_row(OTHER, "STOCKC", end="13:15", ran="13:15:05"),  # after the stop
                entry_row(day=older),  # the day before: its bars went with that day
            ]
        )
        tx.bars_put(bar_rows(STOCK, DAY, DAY_BARS))
        tx.bars_put(bar_rows(OTHER, DAY, [["13:14", 50000], ["13:29", 50500], ["15:29", 51000]]))
        tx.meta_set(SEEN, str(ms(DAY, "13:20")), ms(DAY, "13:20"))  # stopped at 13:20

    opened.write(OWNER, fill)
    settings = config.Settings.from_env({"SUDARSHAN_SCREENER": "on"})
    now = ms(NEXT, "08:50")
    source = LiveSource(opened, None, None, settings, lambda: now, Calendar())
    assert source.new_day(now)

    by = {(e["key"], e["session"]): e for e in opened.read(OWNER, lambda tx: tx.entries_of(1, 0))}
    assert {e["measured_at"] for e in by.values()} == {now}
    yesterday = by[(STOCK, SESSION)]["exits"]
    assert yesterday["1"] == {"p": 100500, "at": ms(DAY, "10:30")}
    assert yesterday["10"] == {"p": 102000, "at": ms(DAY, "12:45")}
    assert yesterday["close"] == {"why": "paused"}, "the minutes after the stop were read as quiet"
    other = by[(OTHER, SESSION)]["exits"]
    assert other["1"] == {"why": "paused"} and other["close"] == {"why": "paused"}
    gone = by[(STOCK, 20261124)]["exits"]
    assert {gone[h]["why"] for h in forward.HORIZONS} == {"no_bars"}
    assert opened.read(OWNER, lambda tx: tx.bars()) == [], "yesterday's bars were kept"
    assert opened.read(OWNER, lambda tx: tx.entries_open(before=20261126)) == []
