"""M9.9: where a future's open interest stands among the days recorded. The day's closing record
keeps each underlying's nearest future under its underlying (a contract's key says nothing once it
has expired), fills the days recorded before it did from the contracts still listed, and a screen
waits for 20 days, as IV rank does."""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from fractions import Fraction

import pytest
from screener_helpers import ms
from test_screener_feed_runtime import health
from test_screener_record import DAY, FUT, _feed, _start, _step, world  # noqa: F401
from test_screener_runs import opened as opened  # noqa: F401  (the fixture)
from test_screener_runtime import Calendar
from test_screener_universe import master as master_fixture  # noqa: F401  (the fixture)

from sudarshan.alerts.market.feedlink import HEALTH
from sudarshan.screener import catalog as cat
from sudarshan.screener import check, options, record, runs, runtime, screen_ops, spec
from sudarshan.screener.runs import Member
from sudarshan.screener.store import KEEP_OI_SESSIONS, OWNER, open_read_only
from sudarshan.screener.types import NO_DATA, SHORT_STORE, Why

RELIANCE_FUT, SBIN_FUT = "NSE_FO|1", "NSE_FO|3"
#: Each of today's nearest futures counts from October's first day (it expires in October).
SINCE = {RELIANCE_FUT: 20261001, SBIN_FUT: 20261001}


def sessions_before(day: str, n: int) -> list[int]:
    """The ``n`` weekdays before ``day``, oldest first, as YYYYMMDD."""
    out, at = [], date.fromisoformat(day)
    while len(out) < n:
        at -= timedelta(days=1)
        if at.weekday() < 5:
            out.append(at.year * 10000 + at.month * 100 + at.day)
    return out[::-1]


def row(key: str, session: int, oi: int) -> dict:
    return {"key": key, "session": session, "oi": oi, "close": 100, "volume": 5, "at": 1}


# ---- the figure ----------------------------------------------------------------------------------------
def test_it_is_the_share_of_the_days_recorded_that_closed_with_less():
    days = tuple(range(1000, 1019))  # 19 days, and today is the 20th
    assert options.percentile(days, 1010) == Fraction(100 * 10, 19)
    assert options.percentile(days, 1000) == 0 and options.percentile(days, 5000) == 100
    assert options.percentile(days[1:], 1010) == Why(SHORT_STORE, (19, 20))
    assert options.percentile((), 1010) == Why(SHORT_STORE, (1, options.MIN_RANK_DAYS))


# ---- the record -----------------------------------------------------------------------------------------
def test_a_row_is_kept_under_the_underlying_only_for_its_nearest_future():
    rows = [row("NSE_FO|1", 20261028, 700), row("NSE_FO|2", 20261028, 300)]
    names = {"NSE_FO|1": "RELIANCE", "NSE_FO|3": "SBIN"}
    assert record.near_rows(rows, names) == [{**rows[0], "key": "near:RELIANCE"}]
    assert record.near_rows(rows[1:], names) == [], "another month never stands in for it"


def test_the_store_keeps_them_apart_from_the_contracts(opened):  # noqa: F811
    days = sessions_before("2026-10-28", 3)

    def fill(tx):
        for i, day in enumerate(days):
            tx.daily_put("oi_daily", [row("NSE_FO|1", day, 100 + i), row("near:RELIANCE", day, 100 + i),
                                      row("near:SBIN", day, 900 - i)])  # fmt: skip

    opened.write(OWNER, fill)
    near = opened.read(OWNER, lambda tx: tx.oi_near(20261028))
    assert {name: sorted(found) for name, found in near.items()} == {
        "RELIANCE": [100, 101, 102], "SBIN": [898, 899, 900],
    }  # fmt: skip
    assert len(opened.read(OWNER, lambda tx: tx.oi_near(days[-1]))["SBIN"]) == 2, "before that day"
    # yesterday's open interest and the build-up board's rows are the contracts' alone
    assert opened.read(OWNER, lambda tx: tx.oi_of_session(days[-1])) == {"NSE_FO|1": 102}
    assert [r["key"] for r in opened.read(OWNER, lambda tx: tx.oi_rows(days[-1]))] == ["NSE_FO|1"]


def test_the_days_recorded_before_are_filled_from_the_contracts_still_listed(opened):  # noqa: F811
    old = sessions_before("2026-10-28", 4)
    names = {"NSE_FO|1": "RELIANCE", "NSE_FO|3": "SBIN"}

    def fill(tx):
        for day in old:
            tx.daily_put("oi_daily", [row("NSE_FO|1", day, day % 100), row("NSE_FO|77", day, 5)])
        return tx.oi_near_fill(names, 20261028, SINCE)

    assert opened.write(OWNER, fill) == 4
    near = opened.read(OWNER, lambda tx: tx.oi_near(20261028))
    assert near.keys() == {"RELIANCE"}, "an expired contract's name is not known, SBIN has no day"
    assert sorted(near["RELIANCE"]) == sorted(day % 100 for day in old)
    # a day that has rows of its own is never filled again, not even for one it lacks
    opened.write(OWNER, lambda tx: tx.daily_put("oi_daily", [row("NSE_FO|3", old[-1], 9)]))
    assert opened.write(OWNER, lambda tx: tx.oi_near_fill(names, 20261028, SINCE)) == 0


def test_days_before_the_last_expiry_are_not_filled_with_the_far_month(opened):  # noqa: F811
    """Review 2. 30 sessions recorded before this release: NSE_FO|9 (November's future) was
    RELIANCE's nearest for the first 25 and has expired; NSE_FO|1 (December's) was followed all
    along by a screen on futures, as next month's then, and is the nearest from the expiry day."""
    days = sessions_before("2026-12-28", 30)
    expiry_day = days[25]

    def before(tx):
        for i, day in enumerate(days):
            rows = [row("NSE_FO|1", day, 2_000 if i < 25 else 90_000)]  # the far month: small
            if i < 25:
                rows.append(row("NSE_FO|9", day, 100_000))  # the nearest then
            tx.daily_put("oi_daily", rows)
        return tx.oi_near_fill({"NSE_FO|1": "RELIANCE"}, 20261228, {"NSE_FO|1": expiry_day})

    assert opened.write(OWNER, before) == 5
    near = opened.read(OWNER, lambda tx: tx.oi_near(20261228))["RELIANCE"]
    assert sorted(near) == [90_000] * 5, "never a day of next month's contract"
    # five days are too few for a figure, so the screen waits in words instead of ranking wrong
    assert options.percentile(near, 95_000) == Why(SHORT_STORE, (6, options.MIN_RANK_DAYS))
    # a future the record cannot date is not filled at all
    names = {"NSE_FO|1": "RELIANCE", "NSE_FO|3": "SBIN"}
    opened.write(OWNER, lambda tx: tx.daily_put("oi_daily", [row("NSE_FO|3", days[0], 7)]))
    assert opened.write(OWNER, lambda tx: tx.oi_near_fill(names, 20261228, {})) == 0


def test_a_future_counts_from_the_first_day_of_the_month_it_expires_in():
    class Listed:
        def __init__(self, key, expiry):
            self.key, self.expiry = key, expiry

    listed = [Listed("NSE_FO|1", date(2026, 12, 29)), Listed("BSE_FO|2", date(2027, 1, 28)),
              Listed("NSE_FO|4", None)]  # fmt: skip
    assert record.near_since(listed) == {"NSE_FO|1": 20261201, "BSE_FO|2": 20270101}
    # on an expiry day the set holds next month's contracts: nothing of this month is theirs
    assert record.near_since([Listed("NSE_FO|1", date(2027, 1, 26))])["NSE_FO|1"] > 20261229


def test_the_days_record_writes_them_and_the_next_day_reads_them(world):  # noqa: F811
    store, make, clock = world
    old = sessions_before(DAY, 2)
    store.write(OWNER, lambda tx: tx.daily_put("oi_daily", [row(FUT, day, 11_000) for day in old]))
    source = make()
    _start(source, clock["now"])
    assert source.oi_history == {}
    for at in ("15:10", "15:25:00"):
        _step(source, ms(DAY, at))
    _feed(source, ms(DAY, "15:44:50"))
    _step(source, ms(DAY, "15:45:00") + 500)
    clock["now"] = ms("2026-10-29", "09:14")
    later = make()
    _start(later, clock["now"])
    assert sorted(later.oi_history["NIFTY"]) == [11_000, 11_000, 12_000]
    assert FUT in later.prev_oi and not any(key.startswith("near:") for key in later.prev_oi)
    # the replay check of that next day reads the same days from the file
    path = store.path
    engine = open_read_only(path)
    try:
        found = check._record_from_db(engine, date(2026, 10, 29), Calendar())
    finally:
        engine.dispose()
    assert sorted(found["oi_history"]["NIFTY"]) == [11_000, 11_000, 12_000]
    assert found["prev_oi"] == later.prev_oi


def test_reading_every_day_kept_of_every_underlying_is_quick(opened):  # noqa: F811
    """120 sessions of 210 underlyings and 700 contracts: one row an underlying comes back."""
    days = sessions_before("2026-10-28", KEEP_OI_SESSIONS)

    def fill(tx):
        for day in days:
            tx.daily_put("oi_daily", [row(f"near:S{i}", day, i + day % 97) for i in range(210)])
            tx.daily_put("oi_daily", [row(f"NSE_FO|{i}", day, i + 1) for i in range(700)])

    opened.write(OWNER, fill)
    near = opened.read(OWNER, lambda tx: tx.oi_near(20261028))
    assert len(near) == 210 and {len(found) for found in near.values()} == {120}


# ---- a run -----------------------------------------------------------------------------------------------
def screen(num: str = "0") -> dict:
    return spec.check(
        {
            "name": "OI percentile",
            "universe": {"kind": "fno_futures"},
            "run": {"on": "close", "tf": 5},
            "where": {"all": [{"id": "c1", "left": {"oi": "oi_pctile"}, "op": "gte",
                               "right": {"num": num}}]},
            "target": None,
        }
    )  # fmt: skip


def frames_at(at: int) -> list[tuple[str, dict]]:
    rows = [(RELIANCE_FUT, {"ltp": 1412.0, "cp": 1400.0, "oi": 1050}),
            (SBIN_FUT, {"ltp": 806.0, "cp": 800.0, "oi": 900})]  # fmt: skip
    return [(k, {"key": k, "ltt": at, "ltq": 1, "ts_recv": at, **b}) for k, b in rows]


def fill_days(store, reliance: int = 25, sbin: int = 7) -> None:
    def fill(tx):
        for name, n in (("RELIANCE", reliance), ("SBIN", sbin)):
            tx.daily_put("oi_daily", [row(f"near:{name}", day, 1001 + 4 * i)
                                      for i, day in enumerate(sessions_before(DAY, n))])  # fmt: skip

    store.write(OWNER, fill)


@pytest.fixture
def live(world):  # noqa: F811
    store, make, clock = world
    fill_days(store)
    source = make()
    source.settings = type(source.settings)(**{**source.settings.__dict__, "max_keys": 320})
    return store, source, clock


def judged(source, stored: dict, boundary: str) -> dict[str, object]:
    at = ms(DAY, boundary)
    found = runs.evaluate(
        spec.compile_plan(stored), source.members(stored["universe"]), source,
        source.context(at, source.market.today),
    )  # fmt: skip
    return {j.member.symbol: j.outcome for j in asyncio.run(found)}


def test_a_live_run_ranks_each_future_and_waits_for_twenty_days(live):
    store, source, clock = live
    stored = screen()
    store.write(OWNER, lambda tx: tx.screen_insert("P", stored, "active", ms(DAY, "09:00")))
    _start(source, clock["now"])
    source.refresh_universes(runtime._active_universes(store), clock["now"])
    at = ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:21:01"):
        source.on_frame(HEALTH, health(at), at)
        for key, body in frames_at(at):
            source.on_frame(key, json.dumps(body).encode(), at)
        clock["now"] = at
        source.persist(source.on_clock(at))
        at += 30_000
    found = judged(source, stored, "09:20")
    # 1,050 is above 1001, 1005, ... 1049: 13 of the 25 days
    reliance = found["RELIANCE30OCT26FUT"]
    assert reliance.kind == "hit" and reliance.values["c1"]["l"] == "52"
    assert screen_ops.values_text(stored, reliance.values) == "OI percentile 52%"
    assert found["SBIN30OCT26FUT"].why == (Why(SHORT_STORE, (8, 20)),)
    # a future the feed sent no open interest of says that, never a rank of nothing
    source._last[RELIANCE_FUT] = {"ltp": 1412.0}
    source.bars.restore(20261028, [])
    whys = judged(source, stored, "09:20")["RELIANCE30OCT26FUT"]
    assert whys.kind in ("not_due", "not_checked")
    member = Member(RELIANCE_FUT, "RELIANCE30OCT26FUT", "NFO", "NSE_FO")
    assert source._oi_rank(member, {"ltp": 1412.0}, ms(DAY, "09:20")) == Why(NO_DATA, ("oi",))


def test_the_replay_check_ranks_them_the_same():
    ticks, at = [], ms(DAY, "09:15:01")
    while at <= ms(DAY, "09:21:05"):
        ticks += [(key, at, body) for key, body in frames_at(at)]
        at += 30_000
    universes = {"fno_futures": [Member(RELIANCE_FUT, "RELIANCE30OCT26FUT", "NFO", "NSE_FO"),
                                 Member(SBIN_FUT, "SBIN30OCT26FUT", "NFO", "NSE_FO")]}  # fmt: skip
    line = {"id": 1, "version": 1, "name": "P", "status": "active", "spec": screen("50"),
            "updated_at": ms(DAY, "09:00")}  # fmt: skip
    history = {"RELIANCE": tuple(1001 + 4 * i for i in range(25)), "SBIN": (1, 2, 3)}
    lines = asyncio.run(
        check.replay_day(
            ticks,
            [line],
            universes,
            Calendar(),
            day=date(2026, 10, 28),
            stored={"oi_history": history},
        )  # fmt: skip
    )
    at_920 = next(found for found in lines if found.at == ms(DAY, "09:20"))
    assert (at_920.matched, at_920.not_checked) == (1, 1)


def test_the_phone_says_what_it_reads_and_when_it_misleads():
    about = cat.OI["oi_pctile"].about
    assert f"up to {KEEP_OI_SESSIONS} days, and this waits for {options.MIN_RANK_DAYS}" in about
    assert "week before the monthly expiry" in about and "split or a bonus" in about
