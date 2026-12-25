"""The put-call ratio and max pain alerts (M10.2, D9): which strikes, which figures, and an
alert through a day (tests/vectors/chain.json). The service's side is test_market_chain_desk.py's.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import pytest

from sudarshan.alerts.market import chain, sessions, spec, strikes
from sudarshan.alerts.market.book import Book
from sudarshan.alerts.market.chain import Reading, Seen
from sudarshan.alerts.market.chains import ChainWatch
from sudarshan.alerts.market.clock import Feed, Market, Pause
from sudarshan.alerts.market.kindbase import Waiting
from sudarshan.alerts.market.store import MarketStore
from sudarshan.autologin.schedule import IST

VECTORS = json.loads((Path(__file__).parent / "vectors" / "chain.json").read_text("utf-8"))
DAY, EXPIRY = date(2026, 12, 28), date(2026, 12, 29)  # a Monday, and NIFTY's Tuesday
KEY = "NSE_INDEX|Nifty 50"
SET_A = tuple(range(2_550_000, 2_655_000, 5_000))
#: Other strikes: the window placed again, one with a strike left out, and the next expiry's.
SETS = {
    "a": (20261229, SET_A[0], SET_A[-1], SET_A),
    "b": (20261229, SET_A[7], SET_A[-1] + 35_000, tuple(s + 35_000 for s in SET_A)),
    "c": (20261229, SET_A[0], SET_A[-1], SET_A[1:]),
    "d": (20270105, SET_A[0], SET_A[-1], SET_A),
}


def ids(name):
    return [case["name"] for case in VECTORS[name]]


def rows(low: int, high: int, step: int, expiry: date = EXPIRY) -> list[dict]:
    """NIFTY's options as OpenAlgo's master lists them."""
    return [
        {"symbol": f"NIFTY{expiry:%d%b%y}{strike}{side}".upper(), "exchange": "NFO",
         "token": f"NSE_FO|{expiry:%d}{strike}{side}", "name": "NIFTY",
         "expiry": f"{expiry:%d-%b-%y}".upper(), "strike": float(strike), "lotsize": 65,
         "tick_size": 0.05, "instrumenttype": side}
        for strike in range(low, high + step, step) for side in ("CE", "PE")
    ]  # fmt: skip


# ---- the definition --------------------------------------------------------------------------------


@pytest.mark.parametrize(("typed", "stored"), VECTORS["level"])
def test_a_typed_level_is_stored_with_two_decimals_or_refused(typed, stored):
    params = {"direction": "either", "level": typed}
    if stored is not None:
        assert spec.check(fields("pcr", params=params), 1)["params"]["level"] == stored
        return
    with pytest.raises(spec.SpecError) as refused:
        spec.check(fields("pcr", params=params), 1)
    assert (refused.value.field, str(refused.value)) == ("level", VECTORS["refusals"]["level"])


@pytest.mark.parametrize(("symbol", "exchange", "offered"), VECTORS["offered"])
def test_only_an_index_whose_chain_the_app_offers(symbol, exchange, offered):
    segment = spec.EXCHANGES[exchange]
    on = {
        "symbol": symbol,
        "exchange": exchange,
        "instrument_key": f"{segment}|1",
        "tick_size": 0.05,
    }
    for kind in ("pcr", "max_pain"):
        if offered:
            assert spec.check(fields(kind, **on), 1)["kind"] == kind
            continue
        with pytest.raises(spec.SpecError) as refused:
            spec.check(fields(kind, **on), 1)
        assert (refused.value.field, str(refused.value)) == (
            "instrument", VECTORS["refusals"]["instrument"])  # fmt: skip


# ---- which strikes ---------------------------------------------------------------------------------


@pytest.mark.parametrize("case", VECTORS["window"], ids=ids("window"))
def test_the_window_follows_the_index(case):
    # a later expiry, and an index whose name only starts as this one's, are not it
    later = rows(24_000, 28_000, 50, EXPIRY + timedelta(days=7))
    other = [r | {"symbol": r["symbol"].replace("NIFTY", "NIFTYNXT50")} for r in later]
    held = strikes.nearest(rows(*case["strikes"]) + later + other, "NIFTY", DAY)
    kept = None
    if "kept" in case:
        low, high = (100 * s for s in case["kept"])
        kept = Seen(20261228, case.get("kept_expiry", 20261229), low, high, ())
    window, got = None, []
    for index in case["index"]:
        spot = round(index * 100)
        if window is None or strikes.outgrown(window, spot):
            window = strikes.place(held, "NIFTY", spot, DAY, kept if window is None else None)
        got.append([window.low // 100, window.high // 100])
        step = case["strikes"][2]
        assert window.strikes == (window.high - window.low) // (100 * step) + 1
        assert len(window.legs) == 2 * window.strikes
        assert {leg.expiry for leg in window.legs} == {EXPIRY}
    assert got == case["want"]


def test_the_expiry_day_is_its_own_chains_and_the_next_day_the_next_ones():
    both = rows(25_000, 27_000, 50) + rows(25_000, 27_000, 50, date(2027, 1, 5))
    for day, expiry in ((EXPIRY, 20261229), (EXPIRY + timedelta(days=1), 20270105)):
        window = strikes.place(strikes.nearest(both, "NIFTY", day), "NIFTY", 2_600_000, day)
        assert window.expiry == expiry and len(window.legs) == chain.LEGS
    assert strikes.nearest(both, "NIFTY", date(2027, 1, 6)) == ()
    assert strikes.place((), "NIFTY", 2_600_000, DAY) is None


# ---- which figures ---------------------------------------------------------------------------------


@pytest.mark.parametrize("case", VECTORS["figures"], ids=ids("figures"))
def test_the_figures_of_one_moment(case):
    listed = sorted(int(s) for s in case["oi"])
    found = [r for r in rows(listed[0], listed[-1], 100) if r["token"]]
    legs = strikes.nearest(found, "NIFTY", DAY)
    window = strikes.place(legs, "NIFTY", listed[len(listed) // 2] * 100, DAY)
    now = 1_000_000_000
    ages, frames = case.get("ages"), {}
    for n, leg in enumerate(window.legs):
        calls, puts = case["oi"][str(leg.strike // 100)]
        heard = now - round(1000 * (ages[n] if ages else 1))
        oi = calls if leg.kind == "CE" else puts
        frames[leg.key] = {"ts_recv": heard, "oi": oi, "ltp": 10.0}
    if "absent" in case:
        del frames[window.legs[case["absent"]].key]
    since = now - 1000 * case["paused_ago"] if "paused_ago" in case else 0
    ago = case.get("followed_ago")
    followed = {} if ago is None else {leg.key: now - 1000 * ago for leg in window.legs}
    got = strikes.read(window, frames, 2_600_000, now, since, followed)
    if "code" in case:
        assert got == Waiting(case["code"], tuple(case["detail"]))
        return
    want = case.get("pcr_exact") or round(float(case["pcr"]) * chain.SCALE)
    assert (got.pcr, got.pain) == (want, case["pain"] * 100)
    assert (got.of - len(got.used), got.of) == (case["left"], len(listed))
    assert (got.at, got.expiry, got.low, got.high) == (
        now, 20261229, listed[0] * 100, listed[-1] * 100)  # fmt: skip


def test_ticks_that_come_while_the_second_is_worked_on_are_no_old_ones():
    """The clock job reads the time, then lets the frames waiting be judged: the newest frames are a
    few milliseconds ahead of that time, the index's and the options' alike."""
    watch = ChainWatch(lambda symbol: rows(25_000, 27_000, 50), asyncio.run)
    watch.put(alert_of("pcr"))
    now, ahead = moment("10:00:00"), moment("10:00:00") + 20
    found = sessions.sessions_of(DAY, trading_day=True)
    frames = {KEY: {"ltp": 26_000.0, "ltt": now, "ts_recv": ahead}}
    watch.step(now, found, frames, 0)  # reads the contract list
    watch.step(now, found, frames, 0)
    assert watch.table["NIFTY"] == Waiting(chain.FIRST, (42, 42)) and len(watch.legs) == 42
    frames |= {key: {"ts_recv": ahead, "oi": 1000, "ltp": 5.0} for key in watch.legs}
    watch.step(now, found, frames, 0)
    assert watch.table["NIFTY"].pcr == chain.SCALE


def watched(at: int):
    """A chain watch on NIFTY at 26,000, its window placed at ``at``: (watch, its frames, one step)."""
    watch = ChainWatch(lambda symbol: rows(25_000, 27_500, 50), asyncio.run)
    watch.put(alert_of("pcr"))
    found, frames = sessions.sessions_of(DAY, trading_day=True), {}

    def step(now: int, index: float = 26_000.0, sends=()):
        frames[KEY] = {"ltp": index, "ltt": now, "ts_recv": now}
        frames.update({key: {"ts_recv": now, "oi": 1000, "ltp": 5.0} for key in sends})
        watch.step(now, found, frames, 0)
        return watch.table["NIFTY"]

    step(at), step(at)  # reads the contract list, then places the window
    return watch, step


def test_an_option_that_stays_in_the_window_as_it_moves_has_been_followed_all_along():
    at = moment("10:00:00")
    watch, step = watched(at)
    first = watch.legs
    assert step(at + 1000, sends=first).__class__ is Reading
    later = at + 5 * 60_000
    step(later, 26_330.0)
    assert len(watch.legs - first) == 14  # seven strikes came in, and seven went out
    waiting = step(later + 1000, 26_330.0)
    assert waiting == Waiting(chain.FIRST, (14, 42))  # not the 28 that sent nothing for 5 minutes
    assert step(later + 2000, 26_330.0, sends=watch.legs - first).__class__ is Reading


def test_the_minutes_a_chain_could_not_be_judged_are_counted_for_its_day():
    at = moment("10:00:00")
    watch, step = watched(at)
    for second in range(1, 151):
        step(at + second * 1000)
    assert watch.unjudged_minutes() == {"NIFTY": 2}
    for second in range(151, 400):
        step(at + second * 1000, sends=watch.legs)
    assert watch.unjudged_minutes() == {"NIFTY": 2}
    step(at + 3 * 3_600_000)  # a clock that stood still counts for seconds, never for hours
    assert watch.unjudged_minutes() == {"NIFTY": 2}
    watch.step(moment("1 09:00:00"), {}, {}, 0)
    assert watch.unjudged_minutes() == {"NIFTY": 0}


# ---- an alert through a day ------------------------------------------------------------------------


def moment(text: str) -> int:
    days, _, clock = text.rpartition(" ")
    hours, minutes, seconds = (int(part) for part in clock.split(":"))
    day = DAY + timedelta(days=int(days or 0))
    at = datetime(day.year, day.month, day.day, hours, minutes, seconds, tzinfo=IST)
    return int(at.timestamp() * 1000)


def said(at: int | None) -> str | None:
    if at is None:
        return None
    when = datetime.fromtimestamp(at / 1000, IST)
    days = (when.date() - DAY).days
    return f"{f'+{days} ' if days else ''}{when:%H:%M:%S}"


def reading(at: int, kind: str, figure: str) -> Reading:
    number, _, letter = figure.partition(" ")
    expiry, low, high, used = SETS[letter or "a"]
    pcr = int(Fraction(number) * chain.SCALE) if kind == "pcr" else chain.SCALE
    pain = int(number) * 100 if kind == "max_pain" else 2_600_000
    return Reading(at, expiry, low, high, used, 21, pcr, pain, 2_601_235)


def fields(kind: str, **changes) -> dict:
    base = {"symbol": "NIFTY", "exchange": "NSE_INDEX", "instrument_key": KEY, "kind": kind,
            "params": {}}  # fmt: skip
    if kind == "pcr":
        base["params"] = {"direction": "above", "level": "1.2"}
    return base | changes


def alert_of(kind: str, **changes) -> spec.Alert:
    row = spec.check(fields(kind, **changes), moment("09:00:00"))
    return spec.Alert.of(row | {"id": 1, "version": 1, "status": "active"})


def through(alert: spec.Alert, case: dict, tmp_path, cards=None) -> tuple[list, list, Book]:
    """The alert judged once a second as the runtime does: (fires, notes, the book). ``cards`` takes
    each change of what its card says of a level passed untold: [when, since when or None]."""
    steps = [(moment(at), figure) for at, figure in case["steps"]]
    pauses = tuple(Pause(moment(a), moment(b)) for a, b in case.get("pauses", ()))
    down, back = (moment(at) for at in case.get("restart", ("00:00:00", "00:00:00")))
    fires, notes, book, now = [], [], Book(), steps[0][0]
    book.put(alert)
    while now <= steps[-1][0] + 8_000:
        figure = [f for at, f in steps if at <= now][-1]
        day = datetime.fromtimestamp(now / 1000, IST).date()
        if now == down:
            book = restarted(book, alert, tmp_path)
        past = [p for p in pauses if p.end <= now]
        if down and back <= now:
            past.append(Pause(down, back, "service"))
        market = Market(
            sessions.day_key(day), sessions.sessions_of(day, trading_day=True),
            sessions.day_key(day - timedelta(1)),
            {}, Feed("connected", True, now), tuple(past),
            chains={"NIFTY": chain.UNREAD if figure is None else reading(now, alert.kind, figure)},
        )  # fmt: skip
        away = any(p.start <= now < p.end for p in pauses) or down <= now < back
        out = []
        if not away:
            frame = {"key": KEY, "ts_recv": now, chain.SOURCE: True}
            out += book.on_tick(frame, now, market).outcomes
            out += book.on_clock(now, market)
        if cards is not None:
            seen = getattr(book.state(1), "derived", None)
            past = said(seen.past) if seen.__class__ is chain.Seen else None
            assert (book.standing(alert) is not None) == (past is not None)
            if past != (cards[-1][1] if cards else None):
                cards.append([said(now), past])
        fires += [o.fire for o in out if o.fire is not None]
        notes += [o.note for o in out if o.note is not None]
        following = [at for at, _ in steps if at > now]
        # the night between two days is not run second by second
        far = following and following[0] - now > 3_600_000 and figure is not None
        now = following[0] if far and now % 60_000 > 58_000 else now + 1_000
    return fires, notes, book


def restarted(book: Book, alert: spec.Alert, tmp_path) -> Book:
    """The states as market.db keeps them across a restart."""
    store = MarketStore(tmp_path / "market.db", ("owner",))
    try:
        row = store.create("owner", fields(alert.kind) | spec.check(fields(alert.kind), 1), 1)
        store.save_states("owner", {row["id"]: (1, book.state(alert.id))}, 1)
        state = store.states("owner")[row["id"]]
    finally:
        store.close()
    again = Book()
    again.put(alert, state)
    return again


@pytest.mark.parametrize("case", VECTORS["pcr"], ids=ids("pcr"))
def test_a_put_call_ratio_through_a_day(case, tmp_path):
    changes = {k: case[k] for k in ("candle_min",) if k in case}
    alert = alert_of("pcr", frequency=case.get("frequency", "every_time"),
                     params={"direction": case["direction"], "level": case["level"]}, **changes)  # fmt: skip
    fires, notes, _ = through(alert, case, tmp_path, cards := [])
    assert cards == case.get("card", cards)
    got = [[said(f.trade_time if f.span is None else f.span[1]), chain.ratio(f.value, f.level),
            "above" if f.direction > 0 else "below",
            None if f.found_later is None else [said(t) for t in f.found_later]]
           for f in fires]  # fmt: skip
    assert got == case["want"]
    assert [said(n.at) for n in notes if n.code == chain.NO_CLOSE] == case.get("notes", [])


@pytest.mark.parametrize("case", VECTORS["max_pain"], ids=ids("max_pain"))
def test_max_pain_through_a_day(case, tmp_path):
    fires, _, _ = through(alert_of("max_pain"), case, tmp_path)
    got = [[said(f.trade_time), str(f.value // 100), str(f.level // 100), f.found_later]
           for f in fires]  # fmt: skip
    assert got == case["want"]
