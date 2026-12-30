"""NIFTY's and BANKNIFTY's own IV rank (M10.2, D9, kind iv_rank): the place in the year held to the page's
cases, the level and an alert through a day (vectors/iv_rank.json), today's IV from the feed's frames, the
year read from the screener's own API, and from when an alert can be set. The desk's side is
test_market_iv_rank_desk.py's."""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from test_market_chain import DAY, KEY, moment, rows, said

from sudarshan.alerts.market import chain, ivstrikes, ownyear, sessions, spec, words
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.clock import Feed, Market
from sudarshan.alerts.market.engine import State
from sudarshan.alerts.market.ivs import IvWatch, IvYears
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.kinds import iv_rank, vix_rank
from sudarshan.alerts.market.ownyear import Own, Reading
from sudarshan.alerts.market.store import MarketStore
from sudarshan.alerts.market.unjudged import cause_of
from sudarshan.screener import record, record_ops
from sudarshan.screener.api import ScreenerApi

VECTORS = json.loads((Path(__file__).parent / "vectors" / "iv_rank.json").read_text("utf-8"))
ABOVE = {"what": "rank", "direction": "above", "level": 80}
MONTH_END, NEXT_END = 20261229, 20270126


def ids(name):
    return [case["name"] for case in VECTORS[name]]


def year_of(case, stamp: int = 1) -> Own | Waiting:
    """The year as the alerts read it: through the screener's own answer."""
    found = [{"session": s, "atm_iv": repr(iv), "source": record.CLOSE if worked else None}
             for s, iv, worked in case["rows"]]  # fmt: skip
    data = record_ops.year_answer({"NIFTY": found[::-1], "BANKNIFTY": []}, VECTORS["before"])
    return ownyear.parse(data, stamp)["NIFTY"]


HALF = year_of(VECTORS["years"][0])


def fields(**changes) -> dict:
    return {"symbol": "NIFTY", "exchange": "NSE_INDEX", "instrument_key": KEY, "kind": "iv_rank",
            "params": ABOVE, "frequency": "every_time"} | changes  # fmt: skip


def alert_of(**changes) -> spec.Alert:
    row = spec.check(fields(**changes), moment("09:00:00"))
    return spec.Alert.of(row | {"id": 1, "version": 1, "status": "active"})


# ---- the definition -------------------------------------------------------------------------------------
@pytest.mark.parametrize(("symbol", "exchange", "offered"), VECTORS["offered"])
def test_only_the_indices_whose_iv_is_kept(symbol, exchange, offered):
    on = {"symbol": symbol, "exchange": exchange, "tick_size": 0.05,
          "instrument_key": f"{spec.EXCHANGES[exchange]}|1"}  # fmt: skip
    if offered:
        assert spec.check(fields(**on), 1)["params"] == ABOVE
        return
    with pytest.raises(spec.SpecError) as refused:
        spec.check(fields(**on), 1)
    assert (refused.value.field, str(refused.value)) == (
        "instrument",
        VECTORS["refusals"]["instrument"],
    )


@pytest.mark.parametrize("level", [0, 100, 50.5, "", None, True])
def test_a_level_is_a_whole_number_from_1_to_99(level):
    with pytest.raises(spec.SpecError) as refused:
        spec.check(fields(params=ABOVE | {"level": level}), 1)
    assert (refused.value.field, str(refused.value)) == ("level", VECTORS["refusals"]["level"])


# ---- the year ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("case", VECTORS["years"], ids=ids("years"))
def test_the_place_is_the_pages(case):
    found, value = year_of(case), round(case["iv"] * 100)
    if case.get("few"):
        assert found == Waiting(ownyear.FEW, case["sessions"])
        return
    assert (len(found.closes), found.worked_out) == (case["sessions"], case["worked_out"])
    assert (found.low / 100, found.high / 100) == (case["low"], case["high"])
    assert vix_rank.place("rank", found, value) == case["rank"]
    assert vix_rank.place("percentile", found, value) == case["percentile"]


@pytest.mark.parametrize("case", VECTORS["levels"], ids=lambda c: f"{c['what']} {c['level']}")
def test_a_level_is_an_iv(case):
    up, down = vix_rank.level_of(case["what"], HALF, case["level"])
    assert [up / 100, down / 100] == case["want"]


def test_the_screeners_answer_leaves_today_out_and_tells_the_two_kinds_of_days_apart():
    found = [{"session": 20261229, "atm_iv": "0.2", "source": None},
             {"session": 20261228, "atm_iv": "13.42", "source": None},
             {"session": 20261224, "atm_iv": None, "source": None},
             {"session": 20261223, "atm_iv": "0.13", "source": "close"}]  # fmt: skip
    assert record_ops.year_answer({"NIFTY": found}, 20261229) == {
        "days": {"NIFTY": [[20261223, 1300, 1], [20261228, 1342, 0]]}
    }
    for bad in (None, {}, {"days": {}}, {"days": {"NIFTY": [[1, 2]], "BANKNIFTY": []}},
                {"days": {"NIFTY": [[20261228, 0, 0]], "BANKNIFTY": []}},
                {"days": {"NIFTY": [[20261228, 1342, 2]], "BANKNIFTY": []}}):  # fmt: skip
        with pytest.raises(ownyear.Unread):
            ownyear.parse(bad, 1)


# ---- an alert through a day --------------------------------------------------------------------------------
def through(alert: spec.Alert, case: dict, book: Book | None = None):
    """The alert judged once a second as the runtime does: (fires, what its card said, the book)."""
    narrow = Own(tuple(iv for iv in HALF.closes if iv <= 1800), 60, 2)
    steps = [(moment(at), iv, more[0] if more else "") for at, iv, *more in case["steps"]]
    fires, cards, now = [], [], steps[0][0]
    if book is None:
        book = Book()
        book.put(alert)
    while now <= steps[-1][0] + 5_000:
        _, iv, what = [step for step in steps if step[0] <= now][-1]
        found = ownyear.LATE if iv is None else Reading(
            now, NEXT_END if what == "expiry" else MONTH_END, 2_600_000, round(iv * 100), 2_601_235,
            narrow if what == "year" else HALF)  # fmt: skip
        market = Market(
            sessions.day_key(DAY), sessions.sessions_of(DAY, trading_day=True),
            sessions.day_key(DAY - timedelta(1)), {}, Feed("connected", True, now),
            ivs={"NIFTY": found},
        )  # fmt: skip
        out = [*book.on_tick({"key": KEY, "ts_recv": now, chain.SOURCE: True}, now, market).outcomes,
               *book.on_clock(now, market)]  # fmt: skip
        fires += [o.fire for o in out if o.fire is not None]
        past = book.state(1).derived.past if book.state(1).derived is not None else None
        assert (book.standing(alert) is not None) == (past is not None)
        if said(past) != (cards[-1][1] if cards else None):
            cards.append([said(now), said(past)])
        now += 1_000
    return fires, cards, book


@pytest.mark.parametrize("case", VECTORS["day"], ids=ids("day"))
def test_an_alert_through_a_day(case):
    alert = alert_of(params={"what": case.get("what", "rank"), "direction": case["direction"],
                             "level": case["level"]})  # fmt: skip
    fires, cards, _ = through(alert, case)
    got = [[said(f.trade_time), ownyear.percent(f.value), "above" if f.direction > 0 else "below",
            f.figure[0]] for f in fires]  # fmt: skip
    assert got == case["want"] and cards == case["card"]


def test_the_words_of_a_fire_say_what_the_place_stands_on():
    [fire], _, book = through(alert_of(), VECTORS["day"][0])
    alert = alert_of()
    assert words.describe(alert, fire, DAY) == (
        "NIFTY IV rank crossed above 80",
        "now 80: IV 17.16%, NIFTY at 26,012.35 · of its last 126 sessions (10.00% to 19.00%), 120 "
        "worked out from closing prices · 29 Dec expiry",
    )
    assert words.condition(alert) == "IV rank in its last year crosses above 80"
    assert iv_rank.amounts(alert, fire) == ("80", "80")
    now = Reading(moment("10:42:00"), MONTH_END, 2_600_000, 1342, 2_601_235, HALF)
    assert iv_rank.today_words(alert, None, SimpleNamespace(ivs={"NIFTY": now}), DAY) == (
        "IV rank 38 at 10:42: 13.42% · rank 80 today is 17.16% or more · of its last 126 sessions "
        "(10.00% to 19.00%), 120 worked out from closing prices")  # fmt: skip
    measured = now._replace(year=HALF._replace(worked_out=0))
    assert "closing prices" not in iv_rank.today_words(
        alert, None, SimpleNamespace(ivs={"NIFTY": measured}), DAY)  # fmt: skip


def test_at_candle_close():
    alert = alert_of(frequency="at_close", candle_min=5)
    case = {"steps": [["09:15:05", 16.9], ["09:22:00", 17.9], ["09:23:00", 16.8], ["09:29:58", 17.3],
                      ["09:30:20", 17.3]]}  # fmt: skip
    [fire], _, _ = through(alert, case)
    lead, detail = words.describe(alert, fire, DAY)
    assert lead == "NIFTY 5-min candle closed with its IV rank above 80"
    assert detail.startswith("81: IV 17.30% (09:25 to 09:30) · of its last 126 sessions")


def test_a_restart_goes_on_from_the_side_it_stood_on(tmp_path):
    """What market.db keeps of it is the session, the month-end and the year: not "first read" again."""
    alert = alert_of()
    _, _, book = through(alert, {"steps": [["09:15:05", 16.9], ["09:20:00", 16.9]]})
    store = MarketStore(tmp_path / "market.db", ("owner",))
    try:
        row = store.create("owner", fields() | spec.check(fields(), 1), 1)
        store.save_states("owner", {row["id"]: (1, book.state(1))}, 1)
        state = store.states("owner")[row["id"]]
    finally:
        store.close()
    assert state.derived == book.state(1).derived._replace(at=None)
    again = Book()
    again.put(alert, state)
    fires, _, _ = through(alert, {"steps": [["09:21:00", 17.5]]}, again)
    assert [f.figure[0] for f in fires] == [83], "what it crossed over the restart is told"
    fresh = Book()
    fresh.put(alert, State())
    assert through(alert, {"steps": [["09:21:00", 17.5]]}, fresh)[0] == []


# ---- today's IV ----------------------------------------------------------------------------------------------
def weekdays(day: date) -> bool:
    return day.weekday() < 5 and day != date(2026, 12, 25)


def watch_on(year=HALF, day: date = DAY, listed=None):
    def away(first: date, expiry: date) -> int:
        return sum(
            weekdays(date.fromordinal(n))
            for n in range(first.toordinal() + 1, expiry.toordinal() + 1)
        )

    both = listed or (rows(25_000, 27_000, 50) + rows(25_000, 27_000, 50, date(2027, 1, 5))
                      + rows(25_000, 27_000, 100, date(2027, 1, 26)))  # fmt: skip
    watch = IvWatch(lambda symbol: both, asyncio.run, lambda symbol: year, away)
    watch.put(alert_of())
    found, frames = sessions.sessions_of(day, trading_day=True), {}

    def step(now: int, index: float = 26_012.35, ivs=None, since: int = 0):
        frames[KEY] = {"ltp": index, "ltt": now, "ts_recv": now}
        for key, iv in (ivs or {}).items():
            frames[key] = {"ts_recv": now, "ltp": 100.0, "oi": 1000, "iv": iv}
        watch.step(now, found, frames, since)
        return watch.table["NIFTY"]

    return watch, step


def test_todays_iv_is_the_records_figure_on_the_month_end_it_ranks_on():
    """Monday 28 December: the 29th is one session away, so the record ranks the day on 26 January, not on
    the 29th nor on the weekly 5th; the mean of the ATM call's and put's IV."""
    watch, step = watch_on()
    at = moment("10:00:00")
    step(at)
    assert step(at + 1000) == ownyear.FIRST and len(watch.legs) == ownyear.LEGS == chain.IV_LEGS
    assert watch.legs == {f"NSE_FO|26{k}{side}" for k in range(25_800, 26_300, 100)
                          for side in ("CE", "PE")}  # fmt: skip
    got = step(at + 2000, ivs={"NSE_FO|2626000CE": 0.131, "NSE_FO|2626000PE": 0.1374})
    assert got == Reading(at + 2000, NEXT_END, 2_600_000, 1342, 2_601_235, HALF)
    percent = step(at + 3000, ivs={"NSE_FO|2626000CE": 13.1, "NSE_FO|2626000PE": 13.74})
    assert percent.iv == 1342, "in either unit"
    # the index nearer the next strike: that one's, once its two options have sent theirs
    assert step(at + 4000, 26_060.0) == ownyear.FIRST
    moved = step(at + 5000, 26_060.0, ivs={"NSE_FO|2626100CE": 0.13, "NSE_FO|2626100PE": 0.13})
    assert (moved.strike, moved.iv) == (2_610_000, 1300)
    # at the window's outermost strike it is placed again, and those that stay are not asked anew
    first = watch.legs
    step(at + 6000, 26_170.0)
    assert len(watch.legs) == 10 and len(watch.legs & first) == 6


def test_an_option_that_is_late_or_has_no_iv_judges_nothing():
    watch, step = watch_on()
    at = moment("10:00:00")
    step(at), step(at + 1000)
    pair = {"NSE_FO|2626000CE": 0.131, "NSE_FO|2626000PE": 0.137}
    assert step(at + 2000, ivs=pair).__class__ is Reading
    assert step(at + 2000 + 120_000).__class__ is Reading, "two minutes at most"
    assert step(at + 2000 + 121_000) == ownyear.LATE
    assert step(at + 130_000, ivs=pair | {"NSE_FO|2626000PE": 0}) == ownyear.EMPTY
    assert step(at + 131_000, ivs=pair).__class__ is Reading
    assert step(at + 132_000, since=at + 131_500) == ownyear.FIRST, "not since the feed paused"
    watch.refuse(True)
    assert step(at + 133_000) == ownyear.REFUSED and watch.legs == frozenset()
    watch.fail()
    assert watch.table["NIFTY"] == ownyear.FAILED
    assert all(code in ownyear.NOTES for code in (ownyear.LATE, ownyear.EMPTY, ownyear.REFUSED))
    assert (
        cause_of("NIFTY", ownyear.LATE) == "iv NIFTY"
        and cause_of("NIFTY", ownyear.FEW) == "iv NIFTY"
    )
    assert (
        cause_of("NIFTY", ownyear.YEAR_UNREAD)
        == cause_of("BANKNIFTY", ownyear.YEAR_OFF)
        == "record"
    )


@pytest.mark.parametrize("year", [ownyear.YEAR_UNREAD, ownyear.YEAR_OFF, Waiting(ownyear.FEW, 12)])
def test_without_a_year_no_option_is_followed(year):
    watch, step = watch_on(year)
    step(moment("10:00:00"))
    assert step(moment("10:00:01")) == year and watch.legs == frozenset()


def test_the_expiry_it_follows_is_the_records_choice_every_day():
    listed = [ivstrikes.universe.listing_of(r) for d in (date(2026, 12, 29), date(2027, 1, 5), date(2027, 1, 26))
              for r in rows(25_900, 26_100, 100, d)]  # fmt: skip
    for day in (date(2026, 12, 21), date(2026, 12, 24), date(2026, 12, 28), date(2026, 12, 29)):
        away = lambda expiry, day=day: sum(  # noqa: E731
            weekdays(date.fromordinal(n))
            for n in range(day.toordinal() + 1, expiry.toordinal() + 1)
        )
        both = rows(25_900, 26_100, 100, date(2026, 12, 29)) + rows(25_900, 26_100, 100, date(2027, 1, 5)) \
            + rows(25_900, 26_100, 100, date(2027, 1, 26))  # fmt: skip
        legs = ivstrikes.month_end(both, "NIFTY", day, away)
        assert {leg.expiry for leg in legs} == {
            record.monthly({r.expiry for r in listed}, day, away)
        }


# ---- the year read from the screener ----------------------------------------------------------------------------
KEY_ALERTS, KEY_OWNER = Fernet(Fernet.generate_key()), Fernet(Fernet.generate_key())


class Store:
    """The screener's store, as much as the op reads of it."""

    def __init__(self, count: int):
        self.count = count

    async def aread(self, principal, read):
        return read(self)

    def daily(self, table, name, limit):
        assert table == "iv_daily" and limit >= 253
        rows = VECTORS["years"][0]["rows"][-self.count :] if name == "NIFTY" else []
        return [{"session": s, "atm_iv": repr(iv), "source": "close" if w else None}
                for s, iv, w in reversed(rows)]  # fmt: skip


async def screener(count: int = 126, *, enabled=True, record_only=False, filling=False):
    desk = SimpleNamespace(
        enabled=enabled, record_only=record_only, store=Store(count), settings=None,
        clock=lambda: int(datetime(2026, 12, 30, 9, 0, tzinfo=sessions_tz()).timestamp() * 1000),
        parts={"past_iv": SimpleNamespace(filling=filling)},
    )  # fmt: skip
    api = ScreenerApi(desk, KEY_OWNER, alerts_fernet=KEY_ALERTS)
    await api.start(0)
    return api


def sessions_tz():
    from sudarshan.autologin.schedule import IST

    return IST


def link_to(api, client, fernet=KEY_ALERTS) -> IvYears:
    return IvYears(f"http://127.0.0.1:{api.port}", client, fernet, refusal=lambda url: None)


def go(scenario):
    return asyncio.run(asyncio.wait_for(scenario(), 30))


def test_the_year_through_the_screeners_own_api():
    """Sealed under the alerts' own key: the owner's key does not open the op, nor this key any other."""

    async def scenario():
        async with httpx.AsyncClient(trust_env=False) as client:
            for record_only in (False, True):
                api = await screener(enabled=not record_only, record_only=record_only, filling=True)
                link = link_to(api, client)
                await link.refresh(moment("09:00:00"))
                assert link.of("NIFTY") == HALF._replace(stamp=moment("09:00:00")) and link.filling
                assert link.of("BANKNIFTY") == Waiting(ownyear.FEW, 0) and link.state == "ok"
                wrong = link_to(api, client, KEY_OWNER)
                await wrong.refresh(moment("09:00:00"))
                assert wrong.of("NIFTY") == ownyear.YEAR_UNREAD and "refused" in wrong.state
                from sudarshan.autologin.handoff import seal

                for op in ("day_record", "state", "delete"):
                    body = seal(KEY_ALERTS, op, principal="sudarshan-alerts", args={})
                    answer = await client.post(f"http://127.0.0.1:{api.port}/v1/{op}", content=body)
                    assert answer.status_code == 403, "the alerts' key opens its one read only"
                await api.close()

    go(scenario)


def test_it_is_read_once_a_day_and_kept_while_the_screener_is_away():
    async def scenario():
        async with httpx.AsyncClient(trust_env=False) as client:
            api = await screener()
            link, reads = link_to(api, client), []
            read = link.read

            async def counted(now):
                reads.append(now)
                return await read(now)

            link.read = counted
            first = moment("08:00:00")
            for at in ("08:00:00", "08:34:00", "08:35:00", "09:15:00", "15:00:00"):
                await link.refresh(moment(at))
            assert reads == [first, moment("08:35:00")], "at the start, then after 08:35"
            await api.close()
            for at in ("1 08:35:00", "1 08:40:00", "1 08:45:00"):
                await link.refresh(moment(at))
            assert len(reads) == 4, "again every ten minutes"
            assert link.of("NIFTY").__class__ is Own, "yesterday's stands meanwhile"
            await link.refresh(moment("3 09:00:00"))
            assert link.of("NIFTY") == ownyear.YEAR_UNREAD, "for three days at most"

    go(scenario)


# ---- from when it can be set ---------------------------------------------------------------------------------------
def test_from_when_an_alert_can_be_set():
    assert ownyear.set_from(DAY, 59, weekdays) == date(2026, 12, 29), "today's is recorded at 15:25"
    assert ownyear.set_from(DAY, 58, weekdays) == date(2026, 12, 30)
    assert ownyear.set_from(date(2026, 12, 24), 59, weekdays) == date(2026, 12, 28), (
        "a holiday, a weekend"
    )
    assert ownyear.set_from(date(2026, 12, 26), 59, weekdays) == date(2026, 12, 29), (
        "set on a Saturday"
    )
    assert ownyear.set_from(DAY, 0, lambda day: False) is None


def test_the_refusal_says_how_many_from_when_and_what_may_bring_it_forward():
    async def scenario(count, filling, **desk):
        async with httpx.AsyncClient(trust_env=False) as client:
            api = await screener(count, filling=filling, **desk)
            try:
                return await link_to(api, client).refusal("nifty", moment("10:00:00"), weekdays)
            finally:
                await api.close()

    assert go(lambda: scenario(60, False)) is None
    assert go(lambda: scenario(8, False)) == (
        "NIFTY's own IV rank needs 60 sessions of its IV, and 8 are kept so far. One is added each trading "
        "day, so it can be set from Wed 10 Mar 2027.")  # fmt: skip
    assert go(lambda: scenario(1, True)) == (
        "NIFTY's own IV rank needs 60 sessions of its IV, and 1 is kept so far. One is added each trading "
        "day, so it can be set from Fri 19 Mar 2027. The days before are read from Upstox in the evening, "
        "which can bring it forward: try again tomorrow.")  # fmt: skip
    assert go(lambda: scenario(126, False, enabled=False)) == ownyear.WORDS["off"].format(
        name="NIFTY"
    )

    async def nobody():
        async with httpx.AsyncClient(trust_env=False) as client:
            link = IvYears("http://127.0.0.1:1", client, KEY_ALERTS, refusal=lambda url: None)
            return await link.refusal("BANKNIFTY", moment("10:00:00"), weekdays)

    assert go(nobody) == ownyear.WORDS["unread"].format(name="BANKNIFTY")
